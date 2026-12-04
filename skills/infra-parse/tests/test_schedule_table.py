import unittest

from infra_parse.emit import schedule
from infra_parse.model import TimeRule

from .test_graph import build

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
STOCKHOLM_DAYTIME_FREEZE = TimeRule("policy:freeze", "block", "Europe/Stockholm", "",
                                    (("weekly", "MON,TUE,WED,THU,FRI,SAT,SUN", "06:00", "23:00"),))


class Table(unittest.TestCase):
    def test_app_a_rows(self):
        # Given
        rules = build("app-a", "head").rules

        # When
        table = schedule.to_table(rules)

        # Then
        self.assertEqual(
            "**When PROD changes** (Europe/Stockholm)\n"
            "\n"
            "| | Mon | Tue | Wed | Thu | Fri | Sat | Sun |\n"
            "| --- | --- | --- | --- | --- | --- | --- | --- |\n"
            "| 03:00 | ships | ships | ships | ships | – | – | – |\n"
            "| 06:00–23:00 | blocked | blocked | blocked | blocked | blocked | blocked | blocked |\n"
            "| other hours | manual only | manual only | manual only | manual only | manual only | manual only"
            " | manual only |",
            table,
        )

    def test_utc_cron_beside_named_zone_gets_dst_footnote(self):
        # Given
        rules = (TimeRule("workflow:nightly.yml", "fire", "UTC", "0 2 * * *"), STOCKHOLM_DAYTIME_FREEZE)

        # When
        table = schedule.to_table(rules)

        # Then
        lines = table.splitlines()
        self.assertEqual("**When PROD changes** (Europe/Stockholm)", lines[0])
        self.assertIn("| 03:00¹ | " + " | ".join(["runs nightly.yml"] * 7) + " |", lines)
        self.assertEqual("¹ nightly.yml fires at 02:00 UTC: 03:00 Europe/Stockholm in winter, 04:00 in summer.",
                         lines[-1])

    def test_no_rules_prints_nothing(self):
        self.assertEqual("", schedule.to_table(()))
        self.assertEqual([], schedule.to_grid(()))


class Zone(unittest.TestCase):
    def test_rules_agreeing_on_a_zone_keep_it(self):
        rules = (TimeRule("k8s:CronJob/jobs/a", "fire", "Etc/UTC", "30 4 * * 6"),
                 TimeRule("workflow:b.yml", "fire", "UTC", "0 1 * * 0"))

        self.assertEqual(["", *DAYS], schedule.to_grid(rules)[0])
        self.assertEqual("**When PROD changes** (UTC)", schedule.to_table(rules).splitlines()[0])

    def test_first_named_zone_wins_over_utc(self):
        rules = (TimeRule("workflow:b.yml", "fire", "UTC", "0 1 * * *"),
                 TimeRule("automation:p/a", "fire", "America/New_York", "0 9 * * 1"),
                 TimeRule("automation:p/b", "fire", "Asia/Tokyo", "0 9 * * 1"))

        self.assertEqual("**When PROD changes** (America/New_York)", schedule.to_table(rules).splitlines()[0])

    def test_conversion_across_midnight_moves_the_day(self):
        # Given
        rules = (TimeRule("workflow:late.yml", "fire", "UTC", "30 23 * * 0"), STOCKHOLM_DAYTIME_FREEZE)

        # When
        grid = schedule.to_grid(rules)

        # Then
        self.assertIn(["00:30¹", "runs late.yml", "–", "–", "–", "–", "–", "–"], grid)


class Grid(unittest.TestCase):
    def test_allow_window_blocks_other_hours(self):
        # Given
        rules = (TimeRule("policy:office", "allow", "UTC", "", (("weekly", "MON,TUE", "09:00", "17:00"),)),)

        # When
        grid = schedule.to_grid(rules)

        # Then
        self.assertEqual([
            ["", *DAYS],
            ["09:00–17:00", "allowed", "allowed", "–", "–", "–", "–", "–"],
            ["other hours", *["blocked"] * 7],
        ], grid)

    def test_one_time_window_is_a_footnote(self):
        # Given
        rules = (TimeRule("policy:xmas", "block", "UTC", "", (("once", "2026-12-24 00:00", "2026-12-27 00:00"),)),)

        # When
        table = schedule.to_table(rules)

        # Then
        self.assertEqual("blocked 2026-12-24 00:00 – 2026-12-27 00:00 (xmas).", table.splitlines()[-1])

    def test_rules_in_one_band_share_a_cell(self):
        rules = (TimeRule("workflow:a.yml", "fire", "UTC", "0 3 * * 1"),
                 TimeRule("k8s:CronJob/jobs/b", "fire", "UTC", "0 3 * * 1"))

        self.assertEqual("runs a.yml, runs b", schedule.to_grid(rules)[1][1])

    def test_frequent_cron_is_one_row_named_by_its_fields(self):
        rules = (TimeRule("k8s:CronJob/jobs/clean", "fire", "UTC", "*/30 * * * *"),)

        self.assertEqual(["cron */30 *", *["runs clean"] * 7], schedule.to_grid(rules)[1])

    def test_monthly_cron_is_a_line_under_the_table_not_a_weekly_row(self):
        # Given
        rules = (TimeRule("workflow:monthly.yml", "fire", "UTC", "0 4 1 * 1"), STOCKHOLM_DAYTIME_FREEZE)

        # When
        table = schedule.to_table(rules)

        # Then
        self.assertNotIn("monthly.yml |", table)
        self.assertEqual("monthly.yml runs 04:00 on day 1 monthly or Mon UTC.", table.splitlines()[-1])

    def test_frequent_cron_in_another_zone_names_its_zone(self):
        rules = (TimeRule("k8s:CronJob/jobs/clean", "fire", "UTC", "*/30 * * * *"), STOCKHOLM_DAYTIME_FREEZE)

        self.assertIn(["cron */30 * UTC", *["runs clean"] * 7], schedule.to_grid(rules))

    def test_window_in_another_zone_moves_with_a_footnote(self):
        # Given
        rules = (TimeRule("automation:p/a", "fire", "Europe/Stockholm", "0 3 * * 1"),
                 TimeRule("policy:night", "block", "UTC", "", (("weekly", "SAT", "22:00", "24:00"),)))

        # When
        table = schedule.to_table(rules)

        # Then
        self.assertIn("| 23:00–01:00¹ | – | – | – | – | – | blocked | – |", table.splitlines())
        self.assertEqual("¹ night starts at 22:00 UTC: 23:00 Europe/Stockholm in winter, 00:00 in summer.",
                         table.splitlines()[-1])
