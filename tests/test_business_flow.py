from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import dedent
import unittest

from how2trust.business_flow import business_flow
from how2trust.capabilities import capability_groups
from how2trust.collaboration import collaboration_graph
from how2trust.project import build_graph


class BusinessFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sources = {
            "orders.py": """
                import sys
                from stock import reserve
                from billing import charge, later

                def wrapper(rows, cb):
                    return buy(rows, cb)

                def buy(rows, cb):
                    if not rows:
                        return
                    cb()
                    for row in rows:
                        if row is None:
                            continue
                        charge(reserve(row))
                    if rows[0]:
                        charge(rows[0])
                    else:
                        reserve(rows[-1])
                    later()

                def recurse(value):
                    if value:
                        return bounce(value - 1)
                    return charge(value)

                def bounce(value):
                    return recurse(value)

                def dead(value):
                    return value
                    charge(value)

                def guarded(allowed):
                    if not allowed:
                        sys.exit(1)
                    return charge(7)

                if __name__ == "__main__":
                    wrapper([], print)
            """,
            "stock.py": "def reserve(row): return row",
            "billing.py": "def charge(item): return item\nasync def later(): return 10",
            "tests/test_order.py": "from orders import buy\ndef test_buy(): buy([], print)",
        }
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, source in sources.items():
                path = root / name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_text(dedent(source).strip() + "\n", encoding="utf-8")
            cls.graph = build_graph(root)
        cls.collab = collaboration_graph(cls.graph)
        cls.flow = business_flow(cls.graph, cls.collab)

    def test_conditions_repeat_calls_in_expression_evaluation_order(self):
        steps = self.flow["steps"]["function:orders.py:buy"]
        guard, loop, conditional, delayed = steps
        self.assertEqual(guard["branches"][0]["steps"][0]["kind"], "return")
        skip, inner, outer = loop["branches"][0]["steps"]
        self.assertEqual(skip["branches"][0]["steps"][0]["kind"], "continue")
        self.assertEqual([inner["targetId"], outer["targetId"]],
                         ["function:stock.py:reserve", "function:billing.py:charge"])
        self.assertEqual(inner["line"], outer["line"])
        self.assertGreater(inner["column"], outer["column"])
        self.assertEqual([b["steps"][0]["targetId"] for b in conditional["branches"]],
                         ["function:billing.py:charge", "function:stock.py:reserve"])
        self.assertEqual(delayed["targetId"], "function:billing.py:later")
        self.assertIn("协程", delayed["activation"])
        self.assertEqual(self.flow["unresolved"]["function:orders.py:buy"], 1)
        edges = {e["id"]: e for e in self.graph["edges"]}
        for call in (inner, outer, delayed, *(b["steps"][0] for b in conditional["branches"])):
            edge = edges[call["edgeId"]]
            self.assertEqual([call[k] for k in ("file", "line", "column", "end", "targetId")],
                             [edge[k] for k in ("file", "line", "column", "end", "target")])

    def test_wrapper_and_real_entry_keep_registration_separate(self):
        wrapper = "function:orders.py:wrapper"
        start, = [s for s in self.flow["starts"] if s["nodeId"] == wrapper and "entryId" in s]
        binding = next(e for e in self.graph["edges"] if e["id"] == start["edgeId"])
        self.assertEqual((binding["source"], binding["target"], binding["kind"]),
                         (start["entryId"], wrapper, "handles"))
        call = self.flow["steps"][wrapper][0]
        self.assertTrue(call["internal"])
        self.assertEqual(call["targetId"], "function:orders.py:buy")
        self.assertIn(call["targetId"], self.flow["steps"])
        self.assertFalse(any("tests/test_order" in s["nodeId"] for s in self.flow["starts"]))
        self.assertNotIn("function:orders.py:dead", self.flow["steps"])

    def test_recursive_references_do_not_copy_subgraphs(self):
        recursive, bounce = "function:orders.py:recurse", "function:orders.py:bounce"
        steps = self.flow["steps"]
        self.assertEqual(steps[bounce][0]["targetId"], recursive)
        self.assertEqual(steps[recursive][0]["branches"][0]["steps"][0]["targetId"], bounce)
        self.assertEqual(steps[recursive][1]["targetId"], "function:billing.py:charge")
        self.assertNotIn("branches", steps[bounce][0])
        self.assertEqual(self.flow, business_flow(self.graph, self.collab))

    def test_standard_exit_keeps_its_condition_before_the_next_business_call(self):
        guard, call, result = self.flow["steps"]["function:orders.py:guarded"]
        self.assertEqual(guard["label"], "if not allowed")
        exit_step, = guard["branches"][0]["steps"]
        self.assertEqual((exit_step["kind"], exit_step["targetName"]), ("raise", "sys.exit"))
        self.assertEqual((call["targetId"], result["kind"]), ("function:billing.py:charge", "return"))

    def test_current_semantic_memberships_change_the_projection(self):
        def make_view(names):
            items = [{"nodeId": n["id"], "capability": names[n["file"]],
                      "refs": [{k: n[k] for k in ("file", "line", "end")}]}
                     for n in self.graph["nodes"] if n["file"] in names and n["kind"] == "module"]
            guide = {"groups": capability_groups(self.graph, items)}
            collaboration = collaboration_graph(self.graph, guide)
            return collaboration, business_flow(self.graph, collaboration)

        named, flow = make_view({"orders.py": "订单", "stock.py": "库存", "billing.py": "账单"})
        loop = flow["steps"]["function:orders.py:buy"][1]
        reserve, charge = loop["branches"][0]["steps"][1:]
        labels = {m["id"]: m["label"] for m in named["modules"]}
        self.assertEqual([labels[reserve["moduleId"]], labels[charge["moduleId"]]], ["库存", "账单"])
        _, merged = make_view({"orders.py": "履约", "stock.py": "履约", "billing.py": "履约"})
        self.assertEqual(merged["steps"], {})
        self.assertEqual(merged["starts"], [])
