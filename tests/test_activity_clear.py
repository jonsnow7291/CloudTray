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


if __name__ == "__main__":
    unittest.main()
