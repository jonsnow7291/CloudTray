import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from cloudtray import config, integration, offline, units


class OfflineTests(unittest.TestCase):
    def setUp(self):
        self.mount = config.Drive(name="G", remote="g:", mode="mount", local="/tmp/G", web="https://drive.google.com")

    def test_entry_points_to_the_folder_and_not_the_whole_drive(self):
        copy = config.Drive(**offline.entry_for(self.mount, ["A", "My Docs"]))
        self.assertEqual((copy.remote, copy.base_remote), ("g:A/My Docs/", "g:"))
        self.assertEqual(copy.local, "/tmp/G-offline/A/My Docs")
        self.assertIn("--drive-skip-gdocs", copy.rclone_flags)

    def test_overlap_detects_parents_and_children_but_not_siblings(self):
        copy = config.Drive(**offline.entry_for(self.mount, ["A"]))
        self.assertIs(offline.overlapping("g:A/sub/", [copy]), copy)
        self.assertIsNone(offline.overlapping("g:AB/", [copy]))

    def test_folder_names_are_safe_in_systemd_units(self):
        copy = config.Drive(**offline.entry_for(self.mount, ["100% $HOME"]))
        unit = units.render_sync(copy, rclone="/usr/bin/rclone")
        self.assertIn("100%% $$HOME", unit)

    def test_overlay_map_lists_offline_folders_of_the_mount(self):
        copy = config.Drive(**offline.entry_for(self.mount, ["A", "B"]))
        self.assertEqual(integration._offline_folders(self.mount, [self.mount, copy]),
                         [{"path": "A/B", "local": "/tmp/G-offline/A/B"}])

    @unittest.skipUnless(shutil.which("rclone"), "needs rclone")
    def test_editing_the_only_file_syncs_thanks_to_the_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            cloud, local = f"{tmp}/cloud", f"{tmp}/local"
            os.makedirs(cloud)
            with open(f"{cloud}/doc.txt", "w") as f:
                f.write("one")
            offline.add_marker(local)
            cmd = ["rclone", "bisync", cloud, local, "--workdir", f"{tmp}/work", "--max-delete", "30",
                   "--config", os.devnull]
            self.assertEqual(subprocess.run(cmd + ["--resync"], capture_output=True).returncode, 0)
            with open(f"{local}/doc.txt", "w") as f:
                f.write("edited content")
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            with open(f"{cloud}/doc.txt") as f:
                self.assertEqual(f.read(), "edited content")

    def test_syncs_share_one_lock_so_they_run_in_turn(self):
        copy = config.Drive(**offline.entry_for(self.mount, ["A"]))
        line = next(l for l in units.render_sync(copy, rclone="/usr/bin/rclone").splitlines() if l.startswith("ExecStart="))
        self.assertRegex(line, r"^ExecStart=\S*flock %t/cloudtray-sync\.lock /usr/bin/rclone bisync ")

    def test_freeing_affects_the_copy_holding_the_item_or_inside_it(self):
        copy = config.Drive(**offline.entry_for(self.mount, ["A", "B"]))
        drives = [self.mount, copy]
        for rel in (["A", "B"], ["A", "B", "f.txt"], ["A"]):
            self.assertEqual(offline.affected_by(self.mount, rel, drives), [copy], rel)
        for rel in (["A", "BC"], ["C"]):
            self.assertEqual(offline.affected_by(self.mount, rel, drives), [], rel)

    def test_a_failed_upload_keeps_the_local_copy(self):
        copy = config.Drive(**offline.entry_for(self.mount, ["A"]))
        with mock.patch.object(offline.subprocess, "run", return_value=mock.Mock(returncode=1)), \
                mock.patch.object(offline.removal, "remove") as remove:
            with self.assertRaises(offline.removal.RemovalError):
                offline.release(copy, mock.Mock())
        remove.assert_not_called()

    @unittest.skipUnless(shutil.which("rclone"), "needs rclone")
    def test_leaving_one_file_out_keeps_the_rest_and_the_cloud_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            cloud, local = f"{tmp}/cloud", f"{tmp}/local"
            os.makedirs(cloud)
            for name in ("a [1].txt", "b.txt"):
                with open(f"{cloud}/{name}", "w") as f:
                    f.write(name)
            offline.add_marker(local)
            filters = f"{tmp}/filters"
            open(filters, "w").close()
            cmd = ["rclone", "bisync", cloud, local, "--workdir", f"{tmp}/work", "--filters-file", filters,
                   "--config", os.devnull]

            def sync(*extra):
                self.assertEqual(subprocess.run(cmd + list(extra), capture_output=True).returncode, 0)

            sync("--resync")
            with open(filters, "w") as f:
                f.write("\n".join(offline.rules_for("a [1].txt")) + "\n")
            sync("--resync")
            os.remove(f"{local}/a [1].txt")
            sync()
            self.assertTrue(os.path.exists(f"{cloud}/a [1].txt"))
            self.assertTrue(os.path.exists(f"{local}/b.txt"))
            self.assertFalse(os.path.exists(f"{local}/a [1].txt"))

    def test_onedrive_syncs_skip_the_personal_vault(self):
        from cloudtray import util
        with tempfile.TemporaryDirectory() as tmp:
            util.add_temp_rules(f"{tmp}/one", "https://onedrive.live.com")
            util.add_temp_rules(f"{tmp}/other", "https://drive.proton.me")
            with open(f"{tmp}/one") as one, open(f"{tmp}/other") as other:
                self.assertIn("- /Almacén personal/**", one.read())
                self.assertNotIn("Vault", other.read())

    def test_two_clouds_cannot_share_a_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = f"{tmp}/config.toml"
            entry = dict(name="A", remote="a:", mode="sync", local=f"{tmp}/folder")
            config.append_drive(entry, path)
            with self.assertRaises(ValueError):
                config.append_drive(dict(entry, name="B", remote="b:"), path)

    def test_line_breaks_in_folder_names_never_reach_a_unit(self):
        with self.assertRaises(ValueError):
            config.Drive(**offline.entry_for(self.mount, ["a\nExecStartPost=/bin/touch /tmp/pwned"]))
