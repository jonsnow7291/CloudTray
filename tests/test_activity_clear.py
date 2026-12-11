import tempfile
import unittest
from unittest import mock

from cloudtray import activity, config


class ClearTest(unittest.TestCase):
    def test_clearing_removes_the_history_and_is_harmless_when_empty(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "STATE_DIR", tmp):
            d = config.Drive(name="G", remote="g:", mode="mount", local=f"{tmp}/m")
            activity.clear(d)  # nothing there yet
            activity.record(d, "uploaded", "a.txt", 10)
            self.assertEqual(len(activity.recent(d)), 1)
            activity.clear(d)
            self.assertEqual(activity.recent(d), [])
            activity.record(d, "downloaded", "b.txt", 5)
            self.assertEqual(len(activity.recent(d)), 1)

    def test_entries_are_structured_newest_first_and_skip_damaged_lines(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "STATE_DIR", tmp):
            d = config.Drive(name="G", remote="g:", mode="mount", local=f"{tmp}/m")
            activity.record(d, "uploaded", "a.txt", 10)
            activity.record(d, "downloaded", "b.txt", 0)
            with open(activity._path(d), "a") as f:
                f.write("not json\n" + '{"time": 1, "kind": "teleported", "name": "x"}\n')
            found = activity.entries(d)
            self.assertEqual([(e["kind"], e["name"], e["size"]) for e in found],
                             [("downloaded", "b.txt", 0), ("uploaded", "a.txt", 10)])
            self.assertEqual(len(activity.entries(d, limit=1)), 1)


if __name__ == "__main__":
    unittest.main()
