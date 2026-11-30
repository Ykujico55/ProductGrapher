import tempfile
import unittest
from pathlib import Path

from how2trust.execution_order import execution_order
from how2trust.project import build_graph


SOURCE = """\
import json

def leaf(value=0, *rest):
    return value

def factory():
    return leaf

def error_type():
    return ValueError

def nested(data, callback):
    结果 = leaf(leaf(1), callback(2))
    factory()()
    return json.loads(str(data))

def choose(x):
    if leaf(x) and leaf(2):
        return leaf(3)
    else:
        raise ValueError()
    leaf(99)

def loops(rows):
    for row in leaf(rows):
        if leaf(row):
            continue
        break
    else:
        leaf(0)
    while leaf(1):
        leaf(2)
        break

def guarded():
    try:
        leaf(1)
    except error_type():
        leaf(2)
    else:
        leaf(3)
    finally:
        leaf(4)

def pending(rows):
    return (leaf(row) for row in leaf(rows) if leaf(1))

def lazy(rows):
    without_call = lambda: leaf(9)
    def child():
        leaf(8)
    return pending(rows)

async def fetch():
    return leaf(1)

def stream():
    yield leaf(2)

async def use():
    iterator = stream()
    return await fetch()

def kwargs(f):
    return f(key=leaf(1), *leaf([2]))

def mapping():
    return {leaf(1):leaf(2), leaf(3):leaf(4)}

def assign_values():
    pipeline = leaf(1)
    left = right = leaf(2)
    first, second = leaf((1, 2))
    value: int = leaf(3)
    default = 42
    alias = default + 1
    not_bound: int

def gates(output):
    return output.errors and leaf(1) and leaf(2) and leaf(3) and leaf(4)

def alternatives(output):
    return output.cached or leaf(9)
"""


def flatten(rows):
    for row in rows:
        yield row
        for branch in row.get("branches", ()):
            yield from flatten(branch["steps"])


class ExecutionOrderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "flow.py").write_text(SOURCE, encoding="utf-8")
            cls.graph = build_graph(root)
        cls.orders = execution_order(cls.graph)

    def rows(self, name):
        return self.orders["function:flow.py:" + name]

    def test_nested_arguments_and_call_sites_link_to_exact_indexed_edges(self):
        rows = self.rows("nested")
        calls = [r for r in rows if r["kind"] == "call"]
        self.assertEqual([r["label"] for r in calls], [
            "leaf(1)", "callback(2)", "leaf(leaf(1), callback(2))", "factory()", "factory()()",
            "str(data)", "json.loads(str(data))"])
        self.assertEqual([r["category"] for r in calls[:4]], ["local", "unresolved", "local", "local"])
        self.assertEqual([r["category"] for r in calls[-2:]], ["builtin", "stdlib"])
        first, second = calls[3:5]
        self.assertEqual(first["column"], second["column"])
        self.assertEqual(first["targetId"], "function:flow.py:factory")
        self.assertNotEqual(second.get("targetId"), first["targetId"])
        edges = {e["id"]: e for e in self.graph["edges"]}
        for step in calls:
            if step["category"] == "local":
                edge = edges[step["edgeId"]]
                self.assertEqual((edge["target"], edge["line"], edge["column"]),
                                 (step["targetId"], step["line"], step["column"]))
        self.assertEqual([r["label"] for r in self.rows("mapping") if r["kind"] == "call"][:4],
                         ["leaf(1)", "leaf(2)", "leaf(3)", "leaf(4)"])
        self.assertEqual([r["label"] for r in self.rows("kwargs")[:2]], ["leaf([2])", "leaf(1)"])

    def test_short_circuit_and_exclusive_branches_stop_at_exits(self):
        rows = self.rows("choose")
        self.assertEqual([s["kind"] for s in rows], ["call", "select", "if"])
        self.assertEqual(rows[1]["branches"][0]["steps"][0]["label"], "leaf(2)")
        branches = rows[-1]["branches"]
        self.assertEqual([[r["kind"] for r in b["steps"]] for b in branches],
                         [["call", "return"], ["call", "raise"]])
        self.assertFalse(any(r["label"] == "leaf(99)" for r in flatten(rows)))

    def test_short_circuit_names_previous_source_predicates(self):
        checks = [r["branches"][0] for r in self.rows("gates") if r["kind"] == "select"]
        self.assertEqual(checks[0]["label"], "「output.errors」为真")
        self.assertEqual(checks[0]["steps"][0]["label"], "leaf(1)")
        self.assertEqual(checks[1]["label"], "「output.errors」、「leaf(1)」均为真")
        self.assertEqual(checks[-1]["label"], "前 4 项均为真，最近一项为「leaf(3)」")
        check = self.rows("alternatives")[0]["branches"][0]
        self.assertEqual((check["label"], check["steps"][0]["label"]), ("「output.cached」为假", "leaf(9)"))

    def test_assignment_names_targets_after_rhs_and_keeps_simple_values(self):
        steps = self.rows("assign_values")
        self.assertEqual([(r["kind"], r["label"]) for r in steps], [
            ("call", "leaf(1)"), ("assign", "写入 pipeline"),
            ("call", "leaf(2)"), ("assign", "写入 left"), ("assign", "写入 right"),
            ("call", "leaf((1, 2))"), ("assign", "解包写入 first, second"),
            ("call", "leaf(3)"), ("assign", "写入 value"), ("assign", "default = 42"),
            ("assign", "alias = default + 1"), ("statement", "仅声明类型 · not_bound")])
        self.assertEqual(steps[0]["line"], steps[1]["line"])

    def test_repeated_tests_and_exception_paths_remain_in_named_branches(self):
        source, loop, repeat = self.rows("loops")
        self.assertEqual(source["label"], "leaf(rows)")
        self.assertEqual(loop["branches"][-1]["steps"][0]["label"], "leaf(0)")
        self.assertEqual(repeat["branches"][0]["steps"][0]["label"], "leaf(1)")
        self.assertEqual(repeat["branches"][1]["steps"][-1]["kind"], "break")
        branches = self.rows("guarded")[0]["branches"]
        self.assertEqual([b["steps"][0]["label"] for b in branches],
                         ["leaf(1)", "error_type()", "leaf(2)", "leaf(3)", "leaf(4)"])
        self.assertIn("finally", branches[-1]["label"])

    def test_delayed_generator_lambda_nested_function_and_await(self):
        first, deferred, last = self.rows("pending")
        self.assertEqual([first["label"], deferred["kind"], last["kind"]], ["leaf(rows)", "deferred", "return"])
        self.assertEqual([r["label"] for r in flatten(deferred["branches"][0]["steps"]) if r["kind"] == "call"],
                         ["leaf(1)", "leaf(row)"])
        self.assertEqual([r["label"] for r in flatten(self.rows("lazy")) if r["kind"] == "call"], ["pending(rows)"])
        self.assertEqual(self.rows("lazy.child")[0]["label"], "leaf(8)")
        calls = [r for r in self.rows("use") if r["kind"] == "call"]
        self.assertIn("迭代", calls[0]["activation"])
        self.assertIn("等待", calls[1]["activation"])
        self.assertEqual([r["kind"] for r in self.rows("use")[-2:]], ["await", "return"])

    def test_repeatable_anchors_belong_to_each_owning_function(self):
        self.assertEqual(self.orders, execution_order(self.graph))
        nodes = {node["id"]: node for node in self.graph["nodes"]}
        for key, rows in self.orders.items():
            owner = nodes[key]
            for row in flatten(rows):
                self.assertEqual(row["file"], owner["file"])
                self.assertLessEqual(owner["line"], row["line"])
                self.assertLessEqual(row["line"], row["end"])
                self.assertLessEqual(row["end"], owner["end"])
