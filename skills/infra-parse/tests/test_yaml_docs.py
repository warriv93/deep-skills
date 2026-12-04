import unittest

from infra_parse import yaml_docs


class Scalars(unittest.TestCase):
    def test_clock_times_stay_strings(self):
        # When
        doc = yaml_docs.parse("startTime: 18:00\nendTime: 06:30\nratio: 1:30.5\n")[0]

        # Then
        self.assertEqual({"startTime": "18:00", "endTime": "06:30", "ratio": "1:30.5"}, doc)

    def test_plain_numbers_still_resolve(self):
        # When
        doc = yaml_docs.parse("replicas: 3\nscale: 1.5\nmode: 0o17\nflag: true\nevent: on\n")[0]

        # Then
        self.assertEqual({"replicas": 3, "scale": 1.5, "mode": "0o17", "flag": True, "event": "on"}, doc)


if __name__ == "__main__":
    unittest.main()
