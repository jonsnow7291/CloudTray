import os
import tempfile
import unittest

from cloudtray import instant


class DebounceTests(unittest.TestCase):
    def test_waits_for_quiet_and_does_not_run_while_syncing_or_paused(self):
        d = instant.Debounce(quiet=10, gap=30)
        self.assertFalse(d.due(100, False, False))  # nothing changed
        d.changed(100)
        self.assertFalse(d.due(105, False, False))  # still being saved
        d.changed(108)
        self.assertFalse(d.due(115, False, False))
        self.assertFalse(d.due(120, True, False))
        self.assertFalse(d.due(120, False, True))
        self.assertTrue(d.due(120, False, False))
        self.assertFalse(d.due(121, False, False))  # only once
        d.changed(121)
        self.assertFalse(d.due(135, False, False))  # too soon after the last run
        self.assertTrue(d.due(151, False, False))


class WatcherTests(unittest.TestCase):
    def test_reports_saves_also_in_new_subfolders_and_skips_temporary_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            watcher = instant.TreeWatcher(tmp)
            self.addCleanup(watcher.close)
            self.assertEqual(watcher.read(), [])
            for name in (".~lock.a#", "x.part", ".cloudtray-offline"):
                open(f"{tmp}/{name}", "w").close()
            self.assertEqual(watcher.read(), [])
            os.makedirs(f"{tmp}/sub")
            watcher.read()
            with open(f"{tmp}/sub/doc.txt", "w") as f:
                f.write("hi")
            self.assertIn(f"{tmp}/sub/doc.txt", watcher.read())
            os.remove(f"{tmp}/sub/doc.txt")
            self.assertEqual(watcher.read(), [f"{tmp}/sub/doc.txt"])
