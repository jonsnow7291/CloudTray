import json
import subprocess
import tempfile
import unittest
from unittest import mock

from cloudtray import config, shortcuts


def sc(id_, name, parent, target=shortcuts.FOLDER):
    return {"id": id_, "name": name, "parents": [parent], "shortcutDetails": {"targetMimeType": target}}


class ShortcutsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.object(config, "STATE_DIR", tmp.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.d = config.Drive(name="G", remote="g:", mode="mount", local="/mnt/g", web="https://drive.google.com")

    def fake_cloud(self, shortcut_list, folders=()):
        calls = []

        def run(*args, timeout=15):
            query = args[4]
            calls.append(query)
            if "'root' in parents" in query:
                data = [s for s in shortcut_list if s["parents"] == ["ROOT"]]
            elif shortcuts.SHORTCUT in query:
                data = shortcut_list
            else:
                data = list(folders)
            return subprocess.CompletedProcess(args, 0, json.dumps(data), "")
        return run, calls

    def test_finds_top_level_and_nested_shortcuts_and_skips_files(self):
        found = [sc("a", "Auropaq", "ROOT"), sc("b", "Tools", "F2"), sc("c", "video.mp4", "ROOT", "video/mp4")]
        folders = [{"id": "F2", "name": "Work", "parents": ["F1"]}, {"id": "F1", "name": "Docs", "parents": ["ROOT"]}]
        run, _ = self.fake_cloud(found, folders)
        with mock.patch.object(shortcuts, "sh", run):
            self.assertEqual(shortcuts.folder_shortcuts(self.d), ["Auropaq", "Docs/Work/Tools"])

    def test_a_shortcut_inside_a_folder_outside_the_drive_is_left_out(self):
        found = [sc("a", "Auropaq", "ROOT"), sc("b", "Tools", "S1")]
        folders = [{"id": "S1", "name": "Shared", "parents": ["SOMEONE ELSE"]}]
        run, _ = self.fake_cloud(found, folders)
        with mock.patch.object(shortcuts, "sh", run):
            self.assertEqual(shortcuts.folder_shortcuts(self.d), ["Auropaq"])

    def test_the_expensive_folder_scan_runs_once_per_new_shortcut(self):
        found = [sc("a", "Auropaq", "ROOT"), sc("b", "Tools", "F1")]
        folders = [{"id": "F1", "name": "Docs", "parents": ["ROOT"]}]
        run, calls = self.fake_cloud(found, folders)
        with mock.patch.object(shortcuts, "sh", run):
            shortcuts.folder_shortcuts(self.d)
            first = len(calls)
            shortcuts.folder_shortcuts(self.d)
        self.assertEqual(len(calls) - first, 1)  # only the cheap "which shortcuts exist" question

    def test_top_level_shortcuts_never_scan_every_folder(self):
        run, calls = self.fake_cloud([sc("a", "Auropaq", "ROOT")])
        with mock.patch.object(shortcuts, "sh", run):
            shortcuts.folder_shortcuts(self.d)
        self.assertFalse(any(shortcuts.FOLDER in q for q in calls))

    def test_a_failed_question_changes_nothing(self):
        failed = lambda *a, timeout=15: subprocess.CompletedProcess(a, 1, "", "boom")
        with mock.patch.object(shortcuts, "sh", failed), mock.patch.object(shortcuts.downloads, "rc_call") as rc:
            self.assertEqual(shortcuts.forget(self.d), 0)
        rc.assert_not_called()

    def test_forget_drops_the_listing_of_each_shortcut(self):
        run, _ = self.fake_cloud([sc("a", "Auropaq", "ROOT"), sc("b", "Ruso", "ROOT")])
        with mock.patch.object(shortcuts, "sh", run), mock.patch.object(shortcuts.downloads, "rc_call", return_value={}) as rc:
            self.assertEqual(shortcuts.forget(self.d), 2)
        self.assertEqual([c.args[2] for c in rc.call_args_list], [{"dir": "Auropaq"}, {"dir": "Ruso"}])
        self.assertEqual({c.args[1] for c in rc.call_args_list}, {"vfs/forget"})

    def test_does_nothing_when_shortcuts_are_hidden_or_the_drive_is_a_subfolder(self):
        hidden = config.Drive(name="G", remote="g:", mode="mount", local="/m", rclone_flags=["--drive-skip-shortcuts"])
        sub = config.Drive(name="G", remote="g:Work", mode="mount", local="/m")
        with mock.patch.object(shortcuts, "sh") as run:
            self.assertEqual((shortcuts.forget(hidden), shortcuts.forget(sub)), (0, 0))
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
