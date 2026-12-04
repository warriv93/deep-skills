import json
import tempfile
import unittest
from pathlib import Path

from .test_flow_change import FIXTURES, committed, run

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
        self.assertEqual("fire", card["schedule"][0]["kind"])

    def test_changed_apps_only(self):
        # Given
        card = card_of(FIXTURES / "app-a")

        # Then
        flow_ids = " ".join(n["id"] for n in view(card, "flow")["nodes"])
        self.assertNotIn("app-b", flow_ids)
        self.assertNotIn("apps", card)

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
        self.assertEqual(["apps/app-a", "apps/app-b"], card["apps"])
        self.assertTrue(all(n["in"] == "both" for v in card["views"] for n in v["nodes"]))
        self.assertTrue(any("app-b" in n["id"] for n in view(card, "flow")["nodes"]))


if __name__ == "__main__":
    unittest.main()
