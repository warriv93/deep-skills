import contextlib
import io
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from infra_parse import cli, graph, snapshot
from infra_parse.model import TimeRule
from infra_parse.vars import Vars

from .git_fixture import committed_repo, repo_with

FIXTURES = Path(__file__).resolve().parent / "fixtures"
PROPERTIES = "{app}/conf/{profile}/deploy.properties"


def build(name, side="base", patterns=(PROPERTIES,)):
    repo = FIXTURES / name / side
    return graph.build(repo, Vars.from_patterns(repo, patterns))


class Build(unittest.TestCase):
    def test_shared_cluster_targets_place_objects_per_cluster(self):
        # Given
        shop = build("orphan")

        # When
        hosts = sorted(e.src for e in shop.in_edges("k8s:Deployment/default/shop", "hosts"))

        # Then
        self.assertEqual(["cluster:cluster-prod", "cluster:cluster-test"], hosts)
        self.assertEqual(
            ["cluster:cluster-test"],
            [e.dst for e in shop.out_edges("target:target-staging", "runs-on")],
        )
        self.assertEqual(
            ["cluster:cluster-test"],
            [e.dst for e in shop.out_edges("target:target-canary", "runs-on")],
        )

    def test_vars_resolve_per_profile(self):
        # Given
        shop = build("orphan")

        # Then
        config = shop.node("k8s:ConfigMap/default/shop-env")
        self.assertFalse(config.ext)
        self.assertEqual({"staging", "canary", "live"}, set(config.attrs["profiles"]))
        self.assertIn(("k8s:Deployment/default/shop", "k8s:ServiceAccount/default/shop", "service-account"),
                      {(e.src, e.dst, e.kind) for e in shop.edges})
        self.assertIn(("k8s:Service/default/shop", "k8s:Deployment/default/shop", "selects"),
                      {(e.src, e.dst, e.kind) for e in shop.edges})

    def test_unresolved_key_marks_node_external(self):
        # Given
        shop = build("orphan", patterns=())

        # Then
        self.assertTrue(shop.node("k8s:ConfigMap/default/{{APP_NAME}}-env").ext)

    def test_undefined_reference_is_external(self):
        # Given
        repo = build("app-a", "head")
        shop = build("orphan")

        # Then
        self.assertTrue(repo.node("target:target-test").ext)
        self.assertTrue(repo.node("target:target-prod").ext)
        self.assertFalse(repo.node("target:target-demo").ext)
        self.assertTrue(shop.node("k8s:Secret/default/shop-secrets").ext)
        self.assertTrue(shop.node("manifests:generated-live/*.yaml").ext)
        self.assertFalse(shop.node("k8s:Service/default/shop").ext)

    def test_dockerfile_stages(self):
        # Given
        shop = build("orphan")

        # Then
        self.assertIn(("workflow:release.yml/build", "docker:services/shop/Dockerfile", "builds"),
                      {(e.src, e.dst, e.kind) for e in shop.edges})
        self.assertIn(("docker:services/shop/Dockerfile#build", "docker:services/shop/Dockerfile#runner", "copies"),
                      {(e.src, e.dst, e.kind) for e in shop.edges})
        self.assertEqual({"BASE_PATH": "/shop"}, shop.node("docker:services/shop/Dockerfile#base").attrs["args"])

    def test_vars_without_an_app_field_resolve_every_manifest(self):
        # Given
        with tempfile.TemporaryDirectory() as tmp:
            repo = repo_with(tmp, {
                "env/prod.env": "NAME=web\n",
                "deploy/service.yaml": "apiVersion: v1\nkind: Service\nmetadata:\n  name: '{{NAME}}'\n",
            })

            # When
            built = graph.build(repo, Vars.from_patterns(repo, ["env/{profile}.env"]))

        # Then
        self.assertFalse(built.node("k8s:Service/default/web").ext)

    def test_skaffold_globs_resolve_beside_the_config_first(self):
        # Given
        with tempfile.TemporaryDirectory() as tmp:
            repo = repo_with(tmp, {
                "service.yaml": SERVICE % "stray",
                "apps/web/kubernetes/skaffold.yaml": SKAFFOLD,
                "apps/web/kubernetes/service.yaml": SERVICE % "web",
            })

            # When
            built = graph.build(repo, Vars.empty())

        # Then
        rendered = {e.dst for e in built.out_edges("skaffold:apps/web/kubernetes/skaffold.yaml#prod", "renders")}
        self.assertEqual({"file:apps/web/kubernetes/service.yaml"}, rendered)
        self.assertEqual("apps/web", built.node("skaffold:apps/web/kubernetes/skaffold.yaml#prod").attrs["app"])

    def test_a_skaffold_config_at_the_repo_root(self):
        # Given
        with tempfile.TemporaryDirectory() as tmp:
            repo = repo_with(tmp, {"skaffold.yaml": SKAFFOLD, "service.yaml": SERVICE % "web"})

            # When
            built = graph.build(repo.resolve(), Vars.empty())

        # Then
        profile = built.node("skaffold:skaffold.yaml#prod")
        self.assertEqual((".", "."), (profile.attrs["dir"], profile.attrs["app"]))
        self.assertEqual(["file:service.yaml"], [e.dst for e in built.out_edges(profile.id, "renders")])


class Schedules(unittest.TestCase):
    def setUp(self):
        self.rules = build("orphan").rules

    def test_gha_cron(self):
        self.assertIn(TimeRule("workflow:nightly.yml", "fire", "UTC", "0 2 * * *"), self.rules)

    def test_automation(self):
        self.assertIn(TimeRule("automation:shop-pipeline/nightly-promotion", "fire", "Europe/Stockholm", "0 3 * * 1-4"),
                      self.rules)

    def test_deploy_policy_weekly_window(self):
        policy = [r for r in self.rules if r.source == "policy:shop-freeze"]
        self.assertEqual("block", policy[0].kind)
        self.assertIn(("weekly", "MON,TUE,WED,THU,FRI,SAT,SUN", "06:00", "23:00"), policy[0].windows)

    def test_deploy_policy_one_time_window(self):
        policy = [r for r in self.rules if r.source == "policy:shop-freeze"]
        self.assertIn(("once", "2026-12-24 00:00", "2026-12-27 00:00"), policy[0].windows)

    def test_cron_job(self):
        self.assertIn(TimeRule("k8s:CronJob/jobs/shop-cleanup", "fire", "Etc/UTC", "*/30 * * * *"), self.rules)

    def test_cron_job_rule_attaches_to_its_resolved_object(self):
        # Given
        with tempfile.TemporaryDirectory() as tmp:
            repo = repo_with(tmp, {
                "env/prod.env": "NAME=web\nAT=0 4 * * *\n",
                "deploy/cleanup.yaml": """
                    apiVersion: batch/v1
                    kind: CronJob
                    metadata:
                      name: '{{NAME}}-cleanup'
                    spec:
                      schedule: '{{AT}}'
                    """,
            })

            # When
            built = graph.build(repo, Vars.from_patterns(repo, ["env/{profile}.env"]))

        # Then
        rule = TimeRule("k8s:CronJob/default/web-cleanup", "fire", "UTC", "0 4 * * *")
        self.assertEqual((rule,), built.rules)
        self.assertEqual((rule,), built.node("k8s:CronJob/default/web-cleanup").attrs["schedule"])

    def test_a_suspended_automation_never_ships(self):
        # Given
        with tempfile.TemporaryDirectory() as tmp:
            repo = repo_with(tmp, {"deploy/pipeline.yaml": THREE_STAGES + AUTOMATION % ("true", "target-c")})

            # When
            built = graph.build(repo, Vars.empty())

        # Then
        self.assertEqual((), built.rules)
        self.assertEqual([], built.out_edges("automation:shop/nightly", "promotes"))
        self.assertTrue(built.node("automation:shop/nightly").attrs["suspended"])

    def test_next_promotes_to_the_following_stage(self):
        # Given
        with tempfile.TemporaryDirectory() as tmp:
            repo = repo_with(tmp, {"deploy/pipeline.yaml": THREE_STAGES,
                                   "deploy/automation.yaml": AUTOMATION % ("false", "'@next'")})

            # When
            built = graph.build(repo, Vars.empty())

        # Then
        self.assertEqual(["target:target-c"], [e.dst for e in built.out_edges("automation:shop/nightly", "promotes")])
        self.assertEqual(1, len(built.rules))


THREE_STAGES = """apiVersion: deploy.cloud.google.com/v1
kind: DeliveryPipeline
metadata:
  name: shop
serialPipeline:
  stages:
    - targetId: target-a
    - targetId: target-b
    - targetId: target-c
"""
AUTOMATION = """---
apiVersion: deploy.cloud.google.com/v1
kind: Automation
metadata:
  name: shop/nightly
suspended: %s
selector:
  targets:
    - id: target-b
rules:
  - timedPromoteReleaseRule:
      id: nightly
      schedule: "0 3 * * *"
      destinationTargetId: %s
"""


class Diff(unittest.TestCase):
    def test_statuses_across_sides(self):
        # Given
        base, head = build("app-a", "base"), build("app-a", "head")

        # When
        diffed = graph.diff(base, head)

        # Then
        self.assertEqual("removed", diffed.node("workflow:app-a-build-devtest.yml").status)
        self.assertEqual("changed", diffed.node("trigger:app-a-build-main.yml/pull_request").status)
        self.assertEqual("added", diffed.node("workflow:app-a-build-main.yml/tag").status)
        self.assertEqual("same", diffed.node("target:target-demo").status)
        self.assertEqual("changed", diffed.node("pipeline:app-a-app-delivery-pipeline/stage2").status)
        self.assertEqual("added", diffed.node("pipeline:app-a-app-delivery-pipeline/stage3").status)
        self.assertEqual("removed", diffed.node("pipeline:app-a-app-devtest-delivery-pipeline").status)
        statuses = {(e.src, e.dst): e.status for e in diffed.edges}
        self.assertEqual("added", statuses[("workflow:app-a-build-main.yml/build", "workflow:app-a-build-main.yml/tag")])

    def test_steps_match_by_name_then_position(self):
        # Given
        base, head = build("rename-only", "base"), build("rename-only", "head")

        # When
        steps = graph.diff(base, head).node("workflow:ship.yml/test").attrs["step_changes"]

        # Then
        self.assertEqual(["same", "changed"], [s["status"] for s in steps])
        self.assertEqual(("name",), steps[1]["fields"])

    def test_no_base_is_all_same(self):
        head = build("app-a", "head")
        self.assertEqual({"same"}, {n.status for n in graph.diff(None, head).nodes})


class PathToProd(unittest.TestCase):
    def test_trigger_to_last_target(self):
        # Given
        head = build("app-a", "head")

        # When
        path = {(e.src, e.dst) for e in graph.path_to_prod(head)}

        # Then
        for edge in [
            ("trigger:app-a-build-main.yml/push", "workflow:app-a-build-main.yml"),
            ("workflow:app-a-build-main.yml/build", "workflow:app-a-build-main.yml/deploy"),
            ("workflow:app-a-build-main.yml/deploy", "pipeline:app-a-app-delivery-pipeline"),
            ("pipeline:app-a-app-delivery-pipeline/stage2", "pipeline:app-a-app-delivery-pipeline/stage3"),
            ("pipeline:app-a-app-delivery-pipeline/stage3", "target:target-prod"),
            ("automation:app-a-app-delivery-pipeline/nightly-prod-promotion", "target:target-prod"),
            ("policy:app-a-app-prod-daytime-freeze", "target:target-prod"),
        ]:
            self.assertIn(edge, path)
        self.assertNotIn("workflow:app-a-build-main.yml/tag", {e for pair in path for e in pair})

    def test_an_added_stage_keeps_the_old_final_target_on_the_path(self):
        # Given
        freeze = """---
apiVersion: deploy.cloud.google.com/v1
kind: DeployPolicy
metadata:
  name: freeze-b
selectors:
  - target:
      id: target-b
"""
        with tempfile.TemporaryDirectory() as tmp:
            sides = []
            for name, pipeline in (("base", THREE_STAGES.replace("    - targetId: target-c\n", "")),
                                   ("head", THREE_STAGES)):
                root = Path(tmp) / name
                (root / "deploy").mkdir(parents=True)
                (root / "deploy/pipeline.yaml").write_text(pipeline + freeze)
                sides.append(graph.build(root, Vars.empty()))

            # When
            path = {(e.src, e.dst) for e in graph.path_to_prod(graph.diff(*sides))}

        # Then
        self.assertIn(("policy:freeze-b", "target:target-b"), path)
        self.assertIn(("pipeline:shop/stage2", "target:target-b"), path)

    def test_through_a_composite_action(self):
        # Given
        with tempfile.TemporaryDirectory() as tmp:
            repo = repo_with(tmp, {
                ".github/workflows/release.yml": """
                    on: push
                    jobs:
                      ship:
                        steps:
                          - uses: ./.github/actions/release
                    """,
                ".github/actions/release/action.yml": """
                    runs:
                      using: composite
                      steps:
                        - with:
                            delivery_pipeline: shop
                    """,
                "deploy/pipeline.yaml": THREE_STAGES,
            })

            # When
            path = {(e.src, e.dst) for e in graph.path_to_prod(graph.build(repo, Vars.empty()))}

        # Then
        self.assertIn(("workflow:release.yml/ship", "action:.github/actions/release"), path)
        self.assertIn(("trigger:release.yml/push", "workflow:release.yml"), path)


class Snapshot(unittest.TestCase):
    def test_base_tree_reads_ref_without_touching_worktree(self):
        # Given
        with tempfile.TemporaryDirectory() as tmp:
            repo = committed_repo(tmp, FIXTURES / "rename-only" / "base")
            workflow = repo / ".github/workflows/ship.yml"
            workflow.write_text("name: edited\n")

            # When
            tree = snapshot.base_tree(repo, "HEAD")

            # Then
            self.assertIn("Run tests", (tree / ".github/workflows/ship.yml").read_text())
            self.assertEqual("name: edited\n", workflow.read_text())

    def test_base_tree_keeps_export_ignored_files(self):
        # Given
        with tempfile.TemporaryDirectory() as tmp:
            repo = repo_with(tmp, {".gitattributes": ".github/** export-ignore\n", **SHIP})

            # When
            tree = snapshot.base_tree(repo, "HEAD")

            # Then
            try:
                self.assertIn("Run tests", (tree / ".github/workflows/ship.yml").read_text())
            finally:
                shutil.rmtree(tree)

    def test_base_is_where_the_branch_left_the_ref(self):
        # Given
        with tempfile.TemporaryDirectory() as tmp:
            repo = repo_with(tmp, SHIP)
            git(repo, "branch", "-M", "main")
            git(repo, "checkout", "-qb", "feature")
            git(repo, "checkout", "-q", "main")
            workflow = repo / ".github/workflows/ship.yml"
            workflow.write_text(workflow.read_text().replace("needs: test", "needs: []"))
            git(repo, "commit", "-qam", "main moves on")
            git(repo, "checkout", "-q", "feature")

            # When
            code, out = emit(repo, "--base", "main", "--emit", "changed")

        # Then
        self.assertEqual((0, "NO-FLOW-CHANGE\n"), (code, out))

    def test_a_base_that_is_an_option_or_no_commit_is_a_usage_error(self):
        # Given
        with tempfile.TemporaryDirectory() as tmp:
            repo = repo_with(tmp, SHIP)
            for ref in ("--output=/tmp/x", "no-such-ref", "HEAD:.github"):
                with self.subTest(ref=ref), contextlib.redirect_stderr(io.StringIO()):
                    # When
                    with self.assertRaises(SystemExit) as raised:
                        emit(repo, "--base=%s" % ref, "--emit", "changed")

                    # Then
                    self.assertEqual(2, raised.exception.code)


class Listing(unittest.TestCase):
    def test_ignored_files_are_not_read(self):
        # Given
        with tempfile.TemporaryDirectory() as tmp:
            repo = repo_with(tmp, {".gitignore": "scratch/\n", **SHIP})
            (repo / "scratch").mkdir()
            (repo / "scratch/pipeline.yaml").write_text(PIPELINE)
            (repo / "untracked.yaml").write_text(PIPELINE.replace("scratch-pipeline", "draft-pipeline"))

            # When
            nodes = {n.id for n in graph.build(repo, Vars.empty()).nodes}

        # Then
        self.assertNotIn("pipeline:scratch-pipeline", nodes)
        self.assertIn("pipeline:draft-pipeline", nodes)

    def test_symlinked_files_are_not_followed_on_either_side(self):
        # Given
        with tempfile.TemporaryDirectory() as tmp:
            outside = Path(tmp) / "outside.yaml"
            outside.write_text(PIPELINE)
            repo = repo_with(tmp, SHIP)
            (repo / "linked.yaml").symlink_to(outside)
            git(repo, "add", "linked.yaml")
            git(repo, "commit", "-qm", "link")

            # When
            head = {n.id for n in graph.build(repo, Vars.empty()).nodes}
            tree = snapshot.base_tree(repo, "HEAD")
            try:
                base = {n.id for n in graph.build(tree, Vars.empty()).nodes}
            finally:
                shutil.rmtree(tree)

        # Then
        self.assertNotIn("pipeline:scratch-pipeline", head)
        self.assertNotIn("pipeline:scratch-pipeline", base)
        self.assertIn("workflow:ship.yml", base)

    def test_a_repo_that_is_no_directory_is_a_usage_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "file").write_text("")
            for repo in (Path(tmp) / "missing", Path(tmp) / "file"):
                with self.subTest(repo=repo), contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as raised:
                        emit(repo, "--emit", "changed")
                    self.assertEqual(2, raised.exception.code)


SERVICE = "apiVersion: v1\nkind: Service\nmetadata:\n  name: %s\n"
SKAFFOLD = """apiVersion: skaffold/v4beta6
kind: Config
profiles:
  - name: prod
    manifests:
      rawYaml: [./service.yaml]
"""
PIPELINE = """apiVersion: deploy.cloud.google.com/v1
kind: DeliveryPipeline
metadata:
  name: scratch-pipeline
"""
SHIP = {".github/workflows/ship.yml": (FIXTURES / "rename-only/base/.github/workflows/ship.yml").read_text()}


def git(repo, *argv):
    subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@example.com", "-c", "user.name=t"] + list(argv),
                   check=True)


def emit(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main([str(a) for a in argv])
    return code, out.getvalue()


if __name__ == "__main__":
    unittest.main()
