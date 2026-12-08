import tempfile
import unittest
from unittest import mock

from cloudtray import config, units, util


class PerformanceTests(unittest.TestCase):
    def test_long_listing_cache_only_where_changes_are_reported(self):
        for web, expected in (("https://drive.google.com", "24h"), ("https://onedrive.live.com", "24h"), ("", "5m")):
            d = config.Drive(name="G", remote="g:", mode="mount", local="/tmp/g", web=web)
            args = units.mount_args(d)
            self.assertEqual(args[args.index("--dir-cache-time") + 1], expected, web)

    def test_log_is_parsed_again_only_after_it_changes(self):
        with tempfile.NamedTemporaryFile("w") as f, mock.patch.object(util, "parse_events", return_value=[]) as parse:
            for _ in range(3):
                util.log_events(f.name)
            self.assertEqual(parse.call_count, 1)
            f.write("more\n")
            f.flush()
            util.log_events(f.name)
            self.assertEqual(parse.call_count, 2)
