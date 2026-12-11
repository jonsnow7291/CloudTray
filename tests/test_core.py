import os
import tempfile
import unittest
from unittest import mock

from cloudtray import config, units, util


class SizeTests(unittest.TestCase):
    def test_parse_size(self):
        self.assertEqual(config.parse_size("5G"), 5_000_000_000)
        self.assertEqual(config.parse_size("500M"), 500_000_000)
        self.assertEqual(config.parse_size("1.5 GB"), 1_500_000_000)
        self.assertEqual(config.parse_size("2048"), 2048)
        with self.assertRaises(ValueError):
            config.parse_size("lots")

    def test_human_size(self):
        with mock.patch.object(util, "language", return_value="en"):  # not the language chosen in this user's settings
            self.assertEqual(util.human_size(0), "0 B")
            self.assertEqual(util.human_size(1500), "1.5 KB")
            self.assertEqual(util.human_size(12_900_000_000), "12.9 GB")
        with mock.patch.object(util, "language", return_value="es"):
            self.assertEqual(util.human_size(1500), "1,5 KB")


class FilterTests(unittest.TestCase):
    def test_rule_roundtrip(self):
        for name in ("Documents", "My [stuff] *new*", "a{b}c", "back\\slash"):
            with tempfile.NamedTemporaryFile("w", suffix=".filters", delete=False) as f:
                f.write(util.filter_rule(name) + "\n# comment\n")
            try:
                self.assertEqual(util.released_folders(f.name), {name})
            finally:
                os.unlink(f.name)

    def test_missing_file(self):
        self.assertEqual(util.released_folders("/nonexistent/file"), set())


class LogTests(unittest.TestCase):
    LOG = [
        "2026/11/16 14:25:02 INFO  : - Path2             File is new                                 - a.txt",
        "2026/11/16 14:25:03 INFO  : - Path1             File is newer                               - b/c d.pdf",
        "2026/11/16 14:26:00 INFO  : - Path2             File was deleted                            - old.txt",
        "2026/11/16 14:26:01 INFO  : something unrelated",
    ]

    def test_parse_events(self):
        events = util.parse_events(self.LOG)
        self.assertEqual(events[0], ("14:26", "deleted", "up", "old.txt"))
        self.assertEqual(events[1], ("14:25", "changed", "down", "b/c d.pdf"))
        self.assertEqual(events[2], ("14:25", "new", "up", "a.txt"))

    def test_last_run(self):
        lines = ["old", "x Bisyncing with Comparison Settings: y", "new"]
        self.assertEqual(util.last_run(lines), lines[1:])


class ConfigTests(unittest.TestCase):
    def test_load_example(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.toml")
            self.assertTrue(config.write_example(path))
            self.assertFalse(config.write_example(path))
            drives = config.load(path)
        self.assertEqual([d.mode for d in drives], ["mount", "sync"])
        self.assertEqual(drives[0].id, "gdrive")
        self.assertEqual(drives[1].timer_unit, "cloudtray-proton-sync.timer")
        self.assertFalse(drives[0].local.startswith("~"))

    def test_invalid_mode(self):
        with self.assertRaises(ValueError):
            config.Drive(name="x", remote="x:", mode="bogus", local="/tmp/x")


class UnitTests(unittest.TestCase):
    def test_paths_with_spaces_are_quoted(self):
        d = config.Drive(name="My Cloud", remote="my cloud:", mode="mount", local="/tmp/my cloud dir")
        text = units.render_mount(d, rclone="/usr/bin/rclone")
        self.assertIn("'/tmp/my cloud dir'", text)
        self.assertIn("--vfs-cache-max-size 5000000000", text)

    def test_sync_unit(self):
        d = config.Drive(name="S", remote="s:", mode="sync", local="/tmp/s", max_delete=25)
        text = units.render_sync(d, rclone="/usr/bin/rclone")
        self.assertIn("bisync s: /tmp/s", text)
        self.assertIn("--max-delete 25", text)
        self.assertIn("Type=oneshot", text)


if __name__ == "__main__":
    unittest.main()
