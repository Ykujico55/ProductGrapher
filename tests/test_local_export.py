import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from how2trust.__main__ import main
from how2trust.llm import ModelClient
from how2trust.local_business import local_material
from how2trust.local_export import local_export_graph
from how2trust.project import build_graph
from how2trust.semantic_store import SemanticStore


class LocalExportTests(unittest.TestCase):
    def test_execution_steps_only_include_complete_selected_bodies(self):
        with TemporaryDirectory() as directory:
            source = ("def helper(): return 7\n"
                      "def send():\n    if True:\n        return helper()\n"
                      "def dispatch(flag):\n    if flag:\n        return send()\n"
                      "    return 'PRIVATE_CALLER_LINE'\n")
            Path(directory, "orders.py").write_text(source, encoding="utf-8")
            graph = build_graph(directory)
            owner = "function:orders.py:send"

            def export(neighbors):
                title, material = local_material(graph, [owner], include_neighbors=neighbors)
                return local_export_graph(graph, {
                    "title": title, "id": "selection",
                    "selectedNodeIds": [n["id"] for n in material["nodes"] if n["role"] == "selected"],
                    "neighborNodeIds": [n["id"] for n in material["nodes"] if n["role"] == "neighbor"],
                    "sourceRanges": material["sources"],
                })

            selected = export(False)
            self.assertEqual(set(selected["executionOrder"]), {owner})
            self.assertNotIn("function:orders.py:helper", json.dumps(selected["executionOrder"]))
            with_neighbors = export(True)
            self.assertEqual(set(with_neighbors["executionOrder"]), {owner, "function:orders.py:helper"})
            self.assertIn("function:orders.py:dispatch", with_neighbors["localBusinessViews"][0]["neighborNodeIds"])
            self.assertNotIn("PRIVATE_CALLER_LINE", json.dumps(with_neighbors))

    def test_selected_cli_export_and_snapshot_scoped_reopening(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            repo = root / "repo"
            repo.mkdir()
            source = "def unrelated(): return 'OUTSIDE_SELECTION'\n\nclass Orders:\n    def send(self): return 7\n"
            (repo / "orders.py").write_text(source, encoding="utf8")
            html, data = root / "local.html", root / "local.json"
            args = ["export", str(repo), "--select", "orders.py::Orders.send", "-o", str(html), "--json", str(data),
                    "--base-url", "http://localhost:9991", "--model", "local-reader"]
            def respond(messages):
                self.assertNotIn("OUTSIDE_SELECTION", str(messages))
                payload = json.loads(messages[-1]["content"])
                node, = payload["nodes"]
                return json.dumps({"groups": [{"nodeIds": [node["id"]], "label": "发货", "text": "返回 7。",
                                               "refs": [{"file": "orders.py", "line": 4, "end": 4}]}]})

            previous = os.environ.get("LOCALAPPDATA")
            if previous is None:
                self.addCleanup(os.environ.pop, "LOCALAPPDATA", None)
            else:
                self.addCleanup(os.environ.__setitem__, "LOCALAPPDATA", previous)
            os.environ["LOCALAPPDATA"] = directory
            with patch.object(ModelClient, "complete", side_effect=respond) as calls:
                self.assertEqual(main(args), 0)
                self.assertEqual(main(args), 0)
                calls.assert_called_once()
            exported = json.loads(data.read_bytes())
            self.assertTrue(exported["localOnly"])
            self.assertEqual(exported["files"]["orders.py"].splitlines(), ["", "", "", "    def send(self): return 7"])
            self.assertNotIn("OUTSIDE_SELECTION", html.read_text(encoding="utf8"))
            self.assertNotIn("unrelated", data.read_text(encoding="utf8"))

            cache = root / "how2trust" / "semantics"
            graph = build_graph(repo)
            SemanticStore(graph, ModelClient(), "", cache, repository=repo).load_local_views()
            self.assertEqual(graph["localBusinessViews"][0]["id"], exported["initialLocalView"])
            (repo / "orders.py").write_text(source.replace("return 7", "return 9"), encoding="utf8")
            new_graph = build_graph(repo)
            SemanticStore(new_graph, ModelClient(), "", cache, repository=repo).load_local_views()
            self.assertNotIn("localBusinessViews", new_graph)
