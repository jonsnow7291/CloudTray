import os
import tempfile
import unittest

from cloudtray import config, removal

TOML = """# my comments stay
[[drive]]
name = "A"
remote = "a:"
mode = "mount"
local = "/tmp/nt/a"

# a note about B
[[drive]]
name = "B"
remote = "b:"
mode = "sync"
local = "/tmp/nt/b"

[[drive]]
name = "C"
remote = "c:"
mode = "mount"
local = "/tmp/nt/c"
"""


class RemoveDriveConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "config.toml")
        with open(self.path, "w") as f:
            f.write(TOML)

    def tearDown(self):
        self.tmp.cleanup()

    def ids(self):
        return [d.id for d in config.load(self.path)]

    def test_remove_middle(self):
        self.assertTrue(config.remove_drive("b", self.path))
        self.assertEqual(self.ids(), ["a", "c"])
        self.assertIn("# my comments stay", open(self.path).read())

    def test_remove_by_remote_and_last_and_first(self):
        self.assertTrue(config.remove_drive("c:", self.path))
        self.assertTrue(config.remove_drive("a", self.path))
        self.assertEqual(self.ids(), ["b"])

    def test_remove_all_then_readd(self):
        for ident in ("a", "b", "c"):
            self.assertTrue(config.remove_drive(ident, self.path))
        self.assertEqual(self.ids(), [])
        config.append_drive(dict(name="Z", remote="z:", mode="mount", local="/tmp/z"), self.path)
        self.assertEqual(self.ids(), ["z"])

    def test_unknown(self):
        self.assertFalse(config.remove_drive("nope", self.path))
        self.assertFalse(config.remove_drive("a", os.path.join(self.tmp.name, "missing.toml")))
        self.assertEqual(self.ids(), ["a", "b", "c"])


class StateFilesTests(unittest.TestCase):
    def test_bisync_listing_selection(self):
        d = config.Drive(name="P", remote="proton:", mode="sync", local="/home/u/ProtonDrive")
        with tempfile.TemporaryDirectory() as tmp:
            names = ["proton_..home_u_ProtonDrive.path1.lst", "proton_..home_u_ProtonDrive.path2.lst-old",
                     "proton_Bills..tmp_other.path1.lst", "gdrive_..home_u_ProtonDrive.path1.lst"]
            for n in names:
                open(os.path.join(tmp, n), "w").close()
            found = sorted(os.path.basename(p) for p in removal.bisync_state_files(d, tmp))
        self.assertEqual(found, sorted(names[:2]))

    def test_safe_to_delete(self):
        self.assertFalse(removal.safe_to_delete("/"))
        self.assertFalse(removal.safe_to_delete(os.path.expanduser("~")))
        self.assertFalse(removal.safe_to_delete("/tmp"))
        self.assertTrue(removal.safe_to_delete(os.path.expanduser("~/SomeCloud")))


if __name__ == "__main__":
    unittest.main()
