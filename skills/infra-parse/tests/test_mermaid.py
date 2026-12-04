import unittest

from .flow_fixture import FIXTURES, emitted, sections


def hand_made(name):
    return sections((FIXTURES / name).read_text())


class PathToProd(unittest.TestCase):
    def test_app_a_matches_hand_made_section(self):
        self.assertEqual(hand_made("pr-body-601.md"), sections(emitted("app-a")))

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


if __name__ == "__main__":
    unittest.main()
