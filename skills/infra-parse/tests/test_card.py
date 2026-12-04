import json
import tempfile
import unittest
from pathlib import Path

from infra_parse import graph
from infra_parse.emit.card import to_card
from infra_parse.emit.schedule import to_sheet
from infra_parse.vars import Vars

from .test_flow_change import FIXTURES, committed, run
from .test_graph import build

PROPERTIES = "{app}/conf/{profile}/deploy.properties"
MAIN = ".github/workflows/app-a-build-main.yml"
DEVTEST = ".github/workflows/app-a-build-devtest.yml"


CARDS = {}


def card_of(fixture):
    if fixture not in CARDS:
        CARDS[fixture] = _card_of(fixture)
    return CARDS[fixture]


def _card_of(fixture):
    with tempfile.TemporaryDirectory() as tmp:
        repo = committed(tmp, fixture / "base", fixture / "head")
        _, out = run(repo, "--base", "HEAD", "--vars", PROPERTIES, "--emit", "card")
        return json.loads(out)


def view(card, view_id):
    return next(v for v in card["views"] if v["id"] == view_id)


def node(card, view_id, node_id):
    return next(n for n in view(card, view_id)["nodes"] if n["id"] == node_id)


def lines(fixture, side, path, excerpt):
    span = excerpt.split()[1]
    first, last = (int(n) for n in span.split("-"))
    return (FIXTURES / "app-a" / side / path).read_text().splitlines()[first - 1:last]


class Card(unittest.TestCase):
    def test_app_a_views_and_excerpts(self):
        # Given
        card = card_of(FIXTURES / "app-a")

        # Then
        self.assertEqual(
            ["flow", "workflow:app-a-build-devtest.yml", "workflow:app-a-build-main.yml",
             "workflow:app-a-run-e2e.yml", "topology"],
            [v["id"] for v in card["views"]],
        )
        tag = node(card, "workflow:app-a-build-main.yml", "workflow:app-a-build-main.yml/tag")
        self.assertEqual("after", tag["in"])
        self.assertTrue(tag["excerpt"].startswith(MAIN + " "))
        self.assertEqual("  tag:", lines(FIXTURES, "head", MAIN, tag["excerpt"])[0].rstrip())
        gone = node(card, "workflow:app-a-build-devtest.yml", "workflow:app-a-build-devtest.yml/build_devtest")
        self.assertEqual("before", gone["in"])
        self.assertTrue(gone["excerpt"].endswith(" L"))
        self.assertIn("build_devtest:", lines(FIXTURES, "base", DEVTEST, gone["excerpt"])[0])
        deploy = node(card, "workflow:app-a-build-main.yml", "workflow:app-a-build-main.yml/deploy")
        self.assertTrue(deploy["mod"])
        self.assertTrue(deploy["changes"])
        self.assertTrue(all("excerpt" not in n for n in view(card, "workflow:app-a-build-main.yml")["nodes"]
                            if n["in"] == "both" and not n["mod"]))

    def test_path_names_each_side(self):
        # Given
        card = card_of(FIXTURES / "app-a")

        # Then
        before = [title for title, _ in card["path"]["b"]]
        after = [title for title, _ in card["path"]["a"]]
        self.assertTrue(any("devtest" in t for t in before))
        self.assertFalse(any("devtest" in t for t in after))
        self.assertIn(["3. target-prod", "added"], card["path"]["a"])
        self.assertIn(["2. target-prod", "changed"], card["path"]["b"])
        self.assertIn(["2. target-demo", "changed"], card["path"]["a"])
        self.assertEqual("fire", card["schedule"]["rules"][0]["kind"])

    def test_a_node_renamed_between_sides_carries_its_before_title(self):
        # Given
        card = card_of(FIXTURES / "app-a")

        # When
        stage = next(n for n in view(card, "flow")["nodes"] if n["t"] == "2. target-demo")
        unchanged = [n for n in view(card, "flow")["nodes"] if n["in"] == "both" and not n["mod"]]

        # Then
        self.assertEqual("2. target-prod", stage["tb"])
        self.assertTrue(all("tb" not in n for n in unchanged))

    def test_schedule_grid_per_side(self):
        # Given
        schedule = card_of(FIXTURES / "app-a")["schedule"]

        # Then
        self.assertEqual("Europe/Stockholm", schedule["zone"])
        self.assertEqual(["", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], schedule["after"]["rows"][0])
        self.assertIn(["03:00", "ships", "ships", "ships", "ships", "–", "–", "–"], schedule["after"]["rows"])
        base_rules = build("app-a", "base").rules
        self.assertEqual(to_sheet(base_rules, "Europe/Stockholm"), schedule["before"])
        self.assertEqual([], schedule["after"]["notes"])

    def test_schedule_before_comes_from_the_base(self):
        # Given
        with tempfile.TemporaryDirectory() as tmp:
            sides = []
            for name, hour in (("base", 2), ("head", 5)):
                workflow = Path(tmp) / name / ".github/workflows/nightly.yml"
                workflow.parent.mkdir(parents=True)
                workflow.write_text("on:\n  schedule:\n    - cron: '0 %d * * *'\njobs: {}\n" % hour)
                sides.append(graph.build(workflow.parents[2], Vars.empty()))

            # When
            schedule = to_card(graph.diff(*sides), [], [])["schedule"]

        # Then
        self.assertEqual("02:00", schedule["before"]["rows"][1][0])
        self.assertEqual("05:00", schedule["after"]["rows"][1][0])

    def test_changed_apps_only(self):
        # Given
        card = card_of(FIXTURES / "app-a")

        # Then
        flow_ids = " ".join(n["id"] for n in view(card, "flow")["nodes"])
        self.assertNotIn("app-b", flow_ids)
        self.assertNotIn("apps", card)

    def test_topology_lanes_say_whether_they_are_a_cluster_or_a_target(self):
        # Given
        card = card_of(FIXTURES / "app-a")

        # Then
        lanes = {lane["id"]: lane["t"] for lane in view(card, "topology")["lanes"]}
        self.assertEqual("cluster cluster-test", lanes["cluster:cluster-test"])
        self.assertEqual("Target target-test", lanes["target:target-test"])

    def test_topology_groups_objects_under_their_target(self):
        # Given
        card = card_of(FIXTURES / "app-a")
        topology = view(card, "topology")

        # Then
        grouped = {n["group"] for n in topology["nodes"] if n.get("group")}
        self.assertIn("target:target-demo", grouped)
        self.assertTrue(any(n["ext"] for n in topology["nodes"]))
        known = {n["id"] for n in topology["nodes"]}
        self.assertTrue(all(e["from"] in known and e["to"] in known for e in topology["edges"]))

    def test_no_base_lists_apps_and_keeps_everything(self):
        # When
        _, out = run(FIXTURES / "app-a" / "head", "--vars", PROPERTIES, "--emit", "card")
        card = json.loads(out)

        # Then
        self.assertEqual([("apps/app-a", "app-a"), ("apps/app-b", "app-b")], [(a["id"], a["title"]) for a in card["apps"]])
        app_a = set(card["apps"][0]["nodes"])
        for member in ("pipeline:app-a-app-delivery-pipeline", "pipeline:app-a-app-delivery-pipeline/stage3",
                       "workflow:app-a-build-main.yml", "workflow:app-a-build-main.yml/deploy",
                       "trigger:app-a-build-main.yml/push", "target:target-demo", "target:target-prod",
                       "automation:app-a-app-delivery-pipeline/nightly-prod-promotion"):
            self.assertIn(member, app_a)
        self.assertTrue(any(i.startswith("k8s:") for i in app_a))
        self.assertFalse(any("app-b" in i for i in app_a if not i.startswith(("target:", "k8s:"))))
        self.assertTrue(app_a & {n["id"] for n in view(card, "topology")["nodes"] if n["id"].startswith("k8s:")})
        self.assertNotIn("before", card["schedule"])
        self.assertTrue(card["schedule"]["after"]["rows"])
        self.assertTrue(all(n["in"] == "both" for v in card["views"] for n in v["nodes"]))
        self.assertTrue(any("app-b" in n["id"] for n in view(card, "flow")["nodes"]))


if __name__ == "__main__":
    unittest.main()
