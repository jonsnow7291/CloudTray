import os
import tempfile
import unittest
from unittest import mock

from cloudtray import config, errors


class CountTests(unittest.TestCase):
    def test_the_count_matches_the_list_and_follows_the_log(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "STATE_DIR", tmp):
            log = f"{tmp}/g.log"
            self.assertEqual(errors.count(log), 0, "no log yet")
            with open(log, "w") as f:
                f.write("2026/12/10 10:00:00 ERROR : a.txt: Failed to copy: couldn't fetch token\n")
                f.write("2026/12/10 10:01:00 ERROR : b.txt: Failed to copy: permission denied\n")
                f.write("2026/12/10 10:02:00 NOTICE: fine, nothing wrong\n")
                f.write('2026/12/10 10:03:00 NOTICE: Skipping unexportable google document "x"\n')
            self.assertEqual(errors.count(log), 2)
            self.assertEqual(errors.count(log), len(errors.problems(log)))
            with open(log, "a") as f:
                f.write("2026/12/10 10:05:00 ERROR : c.txt: Failed to copy: no space left on device\n")
            self.assertEqual(errors.count(log), 3, "a new line is counted without restarting anything")
            errors.record("something the application itself found")
            self.assertEqual(errors.count(log), 4, "what the application recorded counts too")

    def test_the_files_are_not_read_again_while_they_do_not_change(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "STATE_DIR", tmp):
            log = f"{tmp}/g.log"
            with open(log, "w") as f:
                f.write("2026/12/10 10:00:00 ERROR : a: Failed to copy: permission denied\n")
            errors.count(log)
            with mock.patch.object(errors, "problems", side_effect=AssertionError("read again")):
                self.assertEqual(errors.count(log), 1)


if __name__ == "__main__":
    unittest.main()
