import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from infra_parse import cli, flow_change, graph
from infra_parse.vars import Vars

from .git_fixture import committed_repo

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def built(repo):
    return graph.build(repo, Vars.empty())


def committed(tmp, base, head):
    repo = committed_repo(tmp, base)
    shutil.rmtree(repo / ".github")
    for item in Path(head).iterdir():
        target = repo / item.name
        if item.is_dir():
            shutil.rmtree(target, ignore_errors=True)
            shutil.copytree(item, target)
        else:
            shutil.copy(item, target)
    return repo


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main([str(a) for a in argv])
    return code, out.getvalue()


class FlowChange(unittest.TestCase):
    def test_step_rename_is_no_flow_change(self):
        # Given
        fixture = FIXTURES / "rename-only"
        with tempfile.TemporaryDirectory() as tmp:
            repo = committed(tmp, fixture / "base", fixture / "head")

            # When
            code, out = run(repo, "--base", "HEAD", "--emit", "changed")

        # Then
        self.assertEqual((0, "NO-FLOW-CHANGE\n"), (code, out))

    def test_app_a_trigger_and_job_graph(self):
        # Given
        base, head = built(FIXTURES / "app-a" / "base"), built(FIXTURES / "app-a" / "head")

        # When
        found = flow_change.changes(graph.diff(base, head))

        # Then
        self.assertIn(flow_change.FlowChange("trigger", "workflow:app-a-build-main.yml"), found)
        self.assertIn(flow_change.FlowChange("job-graph", "workflow:app-a-build-main.yml"), found)
        self.assertIn(flow_change.FlowChange("job-graph", "workflow:app-a-build-devtest.yml"), found)
        self.assertNotIn(flow_change.FlowChange("trigger", "workflow:app-a-build-devtest.yml"), found)
        self.assertIn(flow_change.FlowChange("stage", "pipeline:app-a-app-delivery-pipeline/stage3"), found)

    def test_moved_automation_schedule(self):
        # Given
        with tempfile.TemporaryDirectory() as tmp:
            head = Path(tmp) / "head"
            shutil.copytree(FIXTURES / "orphan" / "base", head)
            pipeline = head / "services/shop/kubernetes/pipeline.yaml"
            pipeline.write_text(pipeline.read_text().replace('"0 3 * * 1-4"', '"0 4 * * 1-4"'))

            # When
            found = flow_change.changes(graph.diff(built(FIXTURES / "orphan" / "base"), built(head)))

        # Then
        self.assertEqual([flow_change.FlowChange("schedule", "automation:shop-pipeline/nightly-promotion")], found)

    def test_a_job_gaining_a_protected_environment(self):
        # Given
        with tempfile.TemporaryDirectory() as tmp:
            base, head = Path(tmp) / "base", Path(tmp) / "head"
            shutil.copytree(FIXTURES / "rename-only" / "base", base)
            shutil.copytree(base, head)
            workflow = head / ".github/workflows/ship.yml"
            workflow.write_text(workflow.read_text().replace("    needs: test\n", "    needs: test\n    environment: prod\n"))

            # When
            found = flow_change.changes(graph.diff(built(base), built(head)))

        # Then
        self.assertEqual([flow_change.FlowChange("job-graph", "workflow:ship.yml")], found)

    def test_lines(self):
        self.assertEqual("FLOW-CHANGED schedule automation:a/b", flow_change.FlowChange("schedule", "automation:a/b").line())


class Cli(unittest.TestCase):
    def test_card_without_base_lists_apps(self):
        code, out = run(FIXTURES / "orphan" / "head", "--emit", "card")
        card = json.loads(out)
        self.assertEqual(0, code)
        self.assertEqual([], card["holes"])
        self.assertIn("apps", card)

    def test_mermaid_without_base_maps_the_repo(self):
        code, out = run(FIXTURES / "orphan" / "head", "--emit", "mermaid")
        self.assertEqual(0, code)
        self.assertIn("```mermaid", out)
        self.assertNotIn("**Before**", out)

    def test_every_emit_runs(self):
        for emit in ("changed", "mermaid", "schedule", "card"):
            code, _ = run(FIXTURES / "orphan" / "head", "--vars", "{app}/conf/{profile}/deploy.properties",
                          "--emit", emit)
            self.assertEqual(0, code, emit)


if __name__ == "__main__":
    unittest.main()
