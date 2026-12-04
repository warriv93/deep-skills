import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from infra_parse.sources import gha
from infra_parse.vars import Vars

SKILL = Path(__file__).resolve().parents[1]
FIXTURES = SKILL / "tests" / "fixtures"


def write(root, files):
    for rel, text in files.items():
        path = Path(root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text))
    return Path(root)


class Workflows(unittest.TestCase):
    def test_on_key_reads_as_triggers(self):
        # Given
        with tempfile.TemporaryDirectory() as tmp:
            repo = write(tmp, {".github/workflows/ship.yml": """
                on:
                  push:
                    branches: [main]
                  workflow_dispatch:
                jobs:
                  build:
                    runs-on: ubuntu-latest
                    steps:
                      - run: make
                """})

            # When
            graph = gha.read(repo, Vars.empty())

        # Then
        triggers = sorted(n.id for n in graph.nodes if n.kind == "trigger")
        self.assertEqual(["trigger:ship.yml/push", "trigger:ship.yml/workflow_dispatch"], triggers)
        self.assertEqual({"branches": ["main"]}, graph.node("trigger:ship.yml/push").attrs["filter"])
        self.assertNotIn(True, graph.node("workflow:ship.yml").attrs)

    def test_needs_reusable_and_matrix(self):
        # Given
        repo = FIXTURES / "app-a" / "head"

        # When
        graph = gha.read(repo, Vars.empty())

        # Then
        edges = {(e.src, e.dst, e.kind) for e in graph.edges}
        self.assertIn(("workflow:app-a-build-main.yml/build", "workflow:app-a-build-main.yml/deploy", "needs"), edges)
        self.assertIn(("workflow:app-a-build-main.yml/run_tests", "workflow:run-all-tests.yml", "calls"), edges)
        self.assertIn(("workflow:app-a-build-main.yml/deploy", "pipeline:app-a-app-delivery-pipeline", "releases"), edges)
        build = graph.node("workflow:app-a-build-main.yml/build")
        self.assertEqual({"contents": "read", "id-token": "write"}, build.attrs["permissions"])
        self.assertEqual(2, len(build.attrs["strategy"]["matrix"]["include"]))

    def test_composite_action_steps(self):
        # Given
        repo = FIXTURES / "app-a" / "head"

        # When
        graph = gha.read(repo, Vars.empty())

        # Then
        action = graph.node("action:.github/actions/setup-and-cache")
        self.assertEqual(
            ["Install pnpm", "Install Node.js", "Install dependencies"],
            [s["name"] for s in action.attrs["steps"]],
        )
        self.assertIn(
            ("workflow:app-a-build-main.yml/build", "action:.github/actions/setup-and-cache", "uses"),
            {(e.src, e.dst, e.kind) for e in graph.edges},
        )


class Vendor(unittest.TestCase):
    def test_yaml_loads_from_vendor_without_c_extension(self):
        # Given
        probe = textwrap.dedent("""
            import importlib.abc, sys
            class NoCExtension(importlib.abc.MetaPathFinder):
                def find_spec(self, name, path, target=None):
                    if name == "_yaml" or name.endswith("._yaml"):
                        raise ImportError(name)
            sys.meta_path.insert(0, NoCExtension())
            sys.path = [p for p in sys.path if "site-packages" not in p]
            from infra_parse import yaml_docs
            import yaml
            print(yaml.__file__)
            print(yaml.__with_libyaml__)
            print(yaml_docs.parse("on: [push]\\n")[0])
        """)

        # When
        out = subprocess.run(
            [sys.executable, "-S", "-c", probe],
            cwd=SKILL, capture_output=True, text=True, check=True,
            env={**os.environ, "PYTHONPATH": ""},
        ).stdout.splitlines()

        # Then
        self.assertTrue(out[0].startswith(str(SKILL / "vendor" / "yaml")), out[0])
        self.assertEqual("False", out[1])
        self.assertEqual("{'on': ['push']}", out[2])


if __name__ == "__main__":
    unittest.main()
