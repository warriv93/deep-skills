import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import icons  # noqa: E402


class Icons(unittest.TestCase):
    def test_a_title_word_picks_its_group_before_the_summary_does(self):
        self.assertEqual(icons.pick({"title": "Remind drivers before their parking ends", "summary": "a new API"}), "⏰")
        self.assertEqual(icons.pick({"title": "Something vague", "summary": "Refund a double charge"}), "💳")

    def test_a_research_milestone_gets_the_magnifier(self):
        self.assertEqual(icons.pick({"title": "Newsletter flag", "kind": "research"}), "🔍")

    def test_author_is_not_a_login_word(self):
        self.assertEqual(icons.icon("Drafts record their author"), "📝")

    def test_no_keyword_means_no_emoji(self):
        self.assertIsNone(icons.icon("Something vague"))

    def test_the_pass_prints_batch_lines_for_open_untitled_milestones_and_skips_twice_used_ids(self):
        run = {"epics": [{"id": "E", "milestones": [
            {"id": "M1", "title": "Pick several audiences", "status": "draft"},
            {"id": "M2", "title": "🎨 Restyle", "status": "todo"},
            {"id": "M3", "title": "Retire old pages", "status": "done"},
            {"id": "M4", "title": "Shared tables", "status": "draft"},
            {"id": "M4", "title": "Hide SSO", "status": "working"},
            {"id": "M5", "title": "Something vague", "status": "todo"}]}]}
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "podium").mkdir()
            (Path(d) / "podium" / "podium.json").write_text(json.dumps(run))
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                icons.main(["--dir", d])
        self.assertEqual(out.getvalue().splitlines(), ['milestone:M1 title="👥 Pick several audiences"'])
        self.assertEqual(err.getvalue().splitlines(), ["# M4 skipped: id used twice", "# M4 skipped: id used twice", "# M5 no match: Something vague"])


if __name__ == "__main__":
    unittest.main()
