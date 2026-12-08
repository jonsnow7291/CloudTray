import json
import os
import tempfile
import unittest
from unittest import mock

from cloudtray import actions, activity, config, units


class EvictTest(unittest.TestCase):
    def test_removes_clean_files_and_keeps_pending_uploads(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "RCLONE_CACHE", tmp):
            for name, dirty in (("done", False), ("pending", True)):
                for kind, text in (("vfs", "data"), ("vfsMeta", json.dumps({"Dirty": dirty}))):
                    os.makedirs(f"{tmp}/{kind}/g{{x}}/dir", exist_ok=True)
                    with open(f"{tmp}/{kind}/g{{x}}/dir/{name}", "w") as f:
                        f.write(text)
            d = config.Drive(name="G", remote="g:", mode="mount", local=f"{tmp}/mnt")
            _freed, kept = actions.evict(d, ["dir"])
            self.assertEqual(kept, 1)
            self.assertEqual(os.listdir(f"{tmp}/vfs/g{{x}}/dir"), ["pending"])
            self.assertEqual(os.listdir(f"{tmp}/vfsMeta/g{{x}}/dir"), ["pending"])

    def test_mount_cache_limit_has_a_unit(self):
        d = config.Drive(name="G", remote="g:", mode="mount", local="/tmp/g", cache_size="5G")
        args = units.mount_args(d)
        self.assertEqual(args[args.index("--vfs-cache-max-size") + 1], "5000000000B")

    def test_activity_lists_newest_first(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "STATE_DIR", tmp):
            d = config.Drive(name="G", remote="g:", mode="mount", local="/tmp/g")
            activity.record(d, "downloaded", "a.pdf", 10)
            activity.record(d, "freed", "b.pdf", 20)
            lines = activity.recent(d)
        self.assertIn("b.pdf", lines[0])
        self.assertIn("a.pdf", lines[1])
