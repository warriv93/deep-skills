import tempfile
import textwrap
import unittest
from pathlib import Path

from infra_parse import graph, holes
from infra_parse.vars import Vars

FIXTURES = Path(__file__).resolve().parent / "fixtures"
PROPERTIES = "{app}/conf/{profile}/deploy.properties"


def built(path):
    return graph.build(path, Vars.from_patterns(path, (PROPERTIES,)))


def found(name, rule):
    fixture = FIXTURES / name
    if (fixture / "head").is_dir():
        diffed = graph.diff(built(fixture / "base"), built(fixture / "head"))
    else:
        diffed = graph.diff(None, built(fixture))
    return [h for h in holes.find(diffed) if h.rule == rule]


def raised_between(before, after, rule):
    with tempfile.TemporaryDirectory() as tmp:
        sides = []
        for name, files in (("base", before), ("head", after)):
            for rel, text in files.items():
                path = Path(tmp) / name / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(textwrap.dedent(text))
            sides.append(built(Path(tmp) / name))
    return [h for h in holes.find(graph.diff(*sides)) if h.rule == rule]


def workflow(job_permissions, secret=""):
    return {".github/workflows/ship.yml": "permissions:\n  contents: write\njobs:\n  ship:\n%s    steps:\n"
                                          "      - run: make %s\n" % (job_permissions, secret)}


def deployment(env):
    return {"deploy/web.yaml": "apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: web\nspec:\n  template:\n"
                               "    spec:\n      containers:\n        - name: web\n%s" % env}


SECRET_ENV = """\
          env:
            - name: KEY
              valueFrom:
                secretKeyRef:
                  name: web-keys
                  key: key
"""
CLUSTER_PIPELINE = """
    apiVersion: deploy.cloud.google.com/v1
    kind: DeliveryPipeline
    metadata:
      name: web
    serialPipeline:
      stages:
        - targetId: target-web
          profiles: [prod]
    ---
    apiVersion: deploy.cloud.google.com/v1
    kind: Target
    metadata:
      name: target-web
    gke:
      cluster: projects/p/locations/l/clusters/%s
    """
SKAFFOLD = """
    apiVersion: skaffold/v4beta6
    kind: Config
    profiles:
      - name: prod
        manifests:
          rawYaml: [web.yaml]
    """


class Holes(unittest.TestCase):
    def test_needs_skips_producer(self):
        # When
        raised = found("holes/needs-skips-producer", "needs_skips_producer")

        # Then
        self.assertEqual(["workflow:release.yml/deploy"], [h.node_id for h in raised])
        self.assertIn("deploy", raised[0].text)
        self.assertIn("tag", raised[0].text)

    def test_orphaned_profile(self):
        # When
        raised = found("holes/orphaned-profile", "orphaned")

        # Then
        self.assertEqual(["k8s:Deployment/store/shop", "k8s:Service/store/shop"], sorted(h.node_id for h in raised))
        for hole in raised:
            self.assertIn("cluster-prod", hole.text)
            self.assertIn("store", hole.text)
        self.assertEqual(["Deployment", "Service"], sorted(h.text.split()[0] for h in raised))

    def test_app_a_has_no_orphan(self):
        # When
        raised = found("app-a", "orphaned")

        # Then
        self.assertEqual([], raised)

    def test_permissions_widened(self):
        # When
        raised = found("holes/permissions-widened", "permissions_widened")

        # Then
        self.assertEqual(["workflow:release.yml/publish"], [h.node_id for h in raised])
        self.assertIn("contents: read -> write", raised[0].text)

    def test_narrowed_permissions_raise_nothing(self):
        # Given
        fixture = FIXTURES / "holes" / "permissions-widened"

        # When
        diffed = graph.diff(built(fixture / "head"), built(fixture / "base"))

        # Then
        self.assertEqual([], [h for h in holes.find(diffed) if h.rule == "permissions_widened"])

    def test_secret_added(self):
        # When
        raised = found("holes/secret-added", "secret_added")

        # Then
        by_node = {h.node_id: h.text for h in raised}
        self.assertEqual(["k8s:Deployment/default/web", "workflow:release.yml/publish"], sorted(by_node))
        self.assertIn("web-keys", by_node["k8s:Deployment/default/web"])
        self.assertIn("SIGNING_KEY", by_node["workflow:release.yml/publish"])
        self.assertNotIn("REGISTRY_TOKEN", by_node["workflow:release.yml/publish"])

    def test_dropping_narrower_job_permissions_inherits_the_wider_workflow_ones(self):
        # When
        raised = raised_between(workflow("    permissions:\n      contents: read\n"), workflow(""),
                                "permissions_widened")

        # Then
        self.assertEqual(["workflow:ship.yml/ship"], [h.node_id for h in raised])
        self.assertIn("contents: read -> write", raised[0].text)

    def test_a_secret_key_ref_is_a_secret_added(self):
        # When
        raised = raised_between(deployment(""), deployment(SECRET_ENV), "secret_added")

        # Then
        self.assertEqual(["k8s:Deployment/default/web"], [h.node_id for h in raised])
        self.assertIn("web-keys", raised[0].text)

    def test_a_secret_is_new_per_reader(self):
        # Given
        reader = {".github/workflows/other.yml": "jobs:\n  use:\n    steps:\n      - run: echo ${{ secrets.TOKEN }}\n"}

        # When
        raised = raised_between(reader, {**reader, **workflow("", "${{ secrets.TOKEN }}")}, "secret_added")

        # Then
        self.assertEqual(["workflow:ship.yml/ship"], [h.node_id for h in raised])

    def test_a_target_moving_cluster_leaves_its_objects_on_the_old_one(self):
        # Given
        app = {"deploy/skaffold.yaml": SKAFFOLD, **deployment("")}

        # When
        raised = raised_between({**app, "deploy/pipeline.yaml": CLUSTER_PIPELINE % "cluster-old"},
                                {**app, "deploy/pipeline.yaml": CLUSTER_PIPELINE % "cluster-new"}, "orphaned")

        # Then
        self.assertEqual(["k8s:Deployment/default/web"], [h.node_id for h in raised])
        self.assertIn("cluster-old", raised[0].text)

    def test_image_not_released(self):
        # When
        raised = found("holes/image-not-released", "image_not_released")

        # Then
        self.assertEqual(["workflow:release.yml/build"], [h.node_id for h in raised])
        self.assertIn("web-preview", raised[0].text)
        self.assertNotIn("web,", raised[0].text)

    def test_target_outside_app(self):
        # When
        raised = found("holes/target-outside-app", "target_outside_app")

        # Then
        self.assertEqual(["pipeline:web-pipeline/stage2"], [h.node_id for h in raised])
        self.assertIn("apps/api", raised[0].text)

    def test_shared_cluster(self):
        # When
        raised = found("holes/target-outside-app", "shared_cluster")

        # Then
        self.assertEqual(["cluster:cluster-prod"], [h.node_id for h in raised])
        self.assertEqual("cluster cluster-prod hosts Targets of apps/api (target-api), apps/web (target-web)",
                         raised[0].text)

    def test_targets_of_one_app_on_one_cluster_share_nothing(self):
        self.assertEqual([], found("orphan", "shared_cluster"))

    def test_app_a_deploys_a_target_from_app_b(self):
        # When
        raised = found("app-a", "target_outside_app")

        # Then
        self.assertIn("target-demo", " ".join(h.text for h in raised))

    def test_app_a_pushes_a_devtest_image_no_release_deploys(self):
        # When
        raised = found("app-a", "image_not_released")

        # Then
        self.assertIn("app-a-app-devtest", " ".join(h.text for h in raised))

    def test_no_base_raises_no_change_rule(self):
        # When
        diffed = graph.diff(None, built(FIXTURES / "holes" / "secret-added" / "head"))

        # Then
        self.assertEqual([], [h for h in holes.find(diffed) if h.rule in ("secret_added", "permissions_widened")])


if __name__ == "__main__":
    unittest.main()
