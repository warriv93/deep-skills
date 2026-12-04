import tempfile
import textwrap
import unittest
from pathlib import Path

from infra_parse import graph
from infra_parse.emit import mermaid
from infra_parse.vars import Vars

from .flow_fixture import FIXTURES, emitted, sections

RELEASE = """
    on:
      push:
        branches: [%s]
    jobs:
      ship:
        runs-on: ubuntu-latest
        steps:
          - uses: ./.github/actions/release
    """
ACTION = """
    name: release
    runs:
      using: composite
      steps:
        - uses: google-github-actions/create-cloud-deploy-release@v1
          with:
            delivery_pipeline: shop
    """
PIPELINE = """
    apiVersion: deploy.cloud.google.com/v1
    kind: DeliveryPipeline
    metadata:
      name: shop
    serialPipeline:
      stages:
        - targetId: target-staging
          profiles: [staging]
        - targetId: target-live
          profiles: [live]
    ---
    apiVersion: deploy.cloud.google.com/v1
    kind: Target
    metadata:
      name: target-live
    requireApproval: %s
    gke:
      cluster: projects/p/locations/l/clusters/%s
    """
GHA_ONLY = """
    on:
      push:
        branches: [%s]
    jobs:
      lint:
        runs-on: ubuntu-latest
        steps:
          - run: make lint
      test:
        needs: lint
        runs-on: ubuntu-latest
        steps:
          - run: make test
    """


def drawn(before, after, compared=True):
    with tempfile.TemporaryDirectory() as tmp:
        sides = []
        for name, files in (("base", before), ("head", after)):
            root = Path(tmp) / name
            root.mkdir()
            for rel, text in files.items():
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text(textwrap.dedent(text))
            sides.append(graph.build(root, Vars.empty()))
        if not compared:
            return mermaid.to_markdown(graph.diff(None, sides[1]), compared=False)
        return mermaid.to_markdown(graph.diff(*sides))


def released(branch="main", approval="false", cluster="cluster-prod"):
    return {".github/workflows/release.yml": RELEASE % branch, ".github/actions/release/action.yml": ACTION,
            "deploy/pipeline.yaml": PIPELINE % (approval, cluster)}


def hand_made(name):
    return sections((FIXTURES / name).read_text())


class PathToProd(unittest.TestCase):
    def test_app_a_matches_hand_made_section(self):
        pipeline_flow, workflow_flow = emitted("app-a").split("\n\n**app-a-run-e2e.yml**\n\n")
        self.assertEqual(hand_made("pr-body-601.md"), sections(pipeline_flow))
        self.assertIn("push → main", sections(workflow_flow)["After"])

    def test_app_b_matches_hand_made_section(self):
        self.assertEqual(hand_made("pr-body-597.md"), sections(emitted("app-b")))

    def test_unchanged_apps_are_not_drawn(self):
        labels = {label for side in sections(emitted("app-a")).values() for label in side}
        self.assertEqual(set(), {label for label in labels if "app-b" in label})

    def test_targets_outside_the_repo_draw_dashed_and_say_so(self):
        after = emitted("app-a").split("**After**")[1]
        self.assertIn("Target target-prod · prod<br/>not in this repo", after)
        self.assertIn("stroke-dasharray", after)

    def test_a_diagram_without_a_base_has_nothing_to_compare(self):
        from infra_parse import graph
        from infra_parse.emit import mermaid
        from .flow_fixture import PROPERTIES
        from infra_parse.vars import Vars

        head = FIXTURES / "app-a" / "head"
        built = graph.build(head, Vars.from_patterns(head, [PROPERTIES]))
        self.assertEqual("", mermaid.to_markdown(graph.diff(None, built)))


class Shapes(unittest.TestCase):
    def test_a_composite_action_that_releases_draws_its_workflow(self):
        # When
        markdown = drawn(released("main"), released("release"))

        # Then
        after = sections(markdown)["After"]
        self.assertIn("release.yml", after)
        self.assertIn("shop", after)

    def test_a_side_with_no_path_says_so(self):
        # When
        markdown = drawn({"README.md": "x"}, released())

        # Then
        before = markdown.split("**Before**")[1].split("**After**")[0]
        self.assertEqual("_Nothing on the path to PROD._", before.strip())
        self.assertIn("Target target-live", markdown.split("**After**")[1])

    def test_a_pipeline_no_workflow_releases_draws_its_stages(self):
        # Given
        unreleased = {"deploy/pipeline.yaml": PIPELINE % ("false", "cluster-prod")}

        # When
        markdown = drawn({"README.md": "x"}, unreleased)

        # Then
        self.assertIn("Target target-staging", markdown.split("**After**")[1])


class EveryFlowChangeDraws(unittest.TestCase):
    def test_a_target_only_change(self):
        for before, after in ((released(cluster="cluster-a"), released(cluster="cluster-b")),
                              (released(approval="false"), released(approval="true"))):
            with self.subTest(after=after["deploy/pipeline.yaml"][-60:]):
                # When
                shown = sections(drawn(before, after))

                # Then
                for side in ("Before", "After"):
                    live = [status for label, (status, _) in shown[side].items() if "Target target-live" in label]
                    self.assertEqual(["changed"], live, side)

    def test_a_workflow_only_trigger_change(self):
        # When
        markdown = drawn({".github/workflows/ci.yml": GHA_ONLY % "main"},
                         {".github/workflows/ci.yml": GHA_ONLY % "develop"})

        # Then
        shown = sections(markdown)
        self.assertEqual(("changed", False), shown["After"]["push → develop"])
        self.assertEqual(("changed", False), shown["Before"]["push → main"])
        self.assertIn("test", shown["After"])
        self.assertIn("lint", shown["Before"])


class WithoutBase(unittest.TestCase):
    def test_draws_the_current_flow_once(self):
        # When
        markdown = drawn({}, released(), compared=False)

        # Then
        self.assertNotIn("**Before**", markdown)
        self.assertNotIn("**After**", markdown)
        self.assertEqual(1, markdown.count("```mermaid"))
        self.assertIn("Target target-live", markdown)
        self.assertEqual({"same"}, {status for status, _ in sections("**After**\n" + markdown)["After"].values()})

    def test_a_repo_without_pipelines_draws_its_workflows(self):
        # When
        markdown = drawn({}, {".github/workflows/ci.yml": GHA_ONLY % "main"}, compared=False)

        # Then
        self.assertIn("push → main", markdown)


if __name__ == "__main__":
    unittest.main()
