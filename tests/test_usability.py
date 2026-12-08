import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from cloudtray import config, drivesettings, errors, pause

CONFIG = """# my comments stay
[[drive]]
name = "Google Drive"
remote = "gdrive:"   # the account
mode = "mount"
local = "~/GoogleDrive"
cache_size = "5G"

[[drive]]
name = "Proton"
remote = "proton:"
mode = "sync"
local = "~/Proton"
"""


class ErrorTests(unittest.TestCase):
    def test_known_problems_are_explained_and_unknown_ones_kept(self):
        for text, key in (("couldn't fetch token: invalid_grant", "e_login"),
                          ("Get https://x: dial tcp: lookup x: no such host", "e_offline"),
                          ("write /a: no space left on device", "e_disk"),
                          ("googleapi: Error 403: ..., insufficientFilePermissions", "e_permission"),
                          ("Error 403: userRateLimitExceeded", "e_rate")):
            self.assertEqual(errors.known(text), key, text)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "STATE_DIR", tmp):
            self.assertNotIn("invalid_grant", errors.explain("x invalid_grant"))  # plain sentence only
            self.assertEqual(errors.explain("something odd"), "something odd")
            technical = [t for _when, _plain, t in errors.problems("")]
        self.assertIn("x invalid_grant", technical)  # and the original is in the details

    def test_details_come_from_the_log_and_reports_hide_private_data(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "STATE_DIR", tmp):
            with open(f"{tmp}/g.log", "w") as f:
                f.write("2026/01/02 10:00:00 INFO  : fine\n"
                        "2026/01/02 10:00:01 NOTICE: just a note\n"
                        "2026/01/02 10:00:02 ERROR : a.txt: dial tcp: no such host\n"
                        "2026/01/02 10:00:03 ERROR : a.pdf: vfs cache: detected external removal of cache file\n")
            found = errors.problems(f"{tmp}/g.log")
        self.assertEqual([(w, bool(p)) for w, p, _t in found], [("2026/01/02 10:00:02", True)])
        clean = errors.redact(f"{config.HOME}/x ana@example.com access_token=abcdefgh12345 "
                              "id 1kuhHS17v_YEuBPt_ZwGhoNg_R1XJN2db")
        for private in (config.HOME, "ana@example.com", "abcdefgh12345", "1kuhHS17v"):
            self.assertNotIn(private, clean)


class DriveSettingsTests(unittest.TestCase):
    def test_update_changes_only_that_drive_and_keeps_comments(self):
        with tempfile.NamedTemporaryFile("w+", suffix=".toml") as f:
            f.write(CONFIG)
            f.flush()
            self.assertTrue(config.update_drive("gdrive", {"cache_size": "20G", "name": 'My "Drive"'}, f.name))
            self.assertTrue(config.update_drive("proton", {"note": "x"}, f.name))
            google, proton = config.load(f.name)
            self.assertEqual((google.cache_size, google.name), ("20G", 'My "Drive"'))
            self.assertEqual((proton.name, proton.note), ("Proton", "x"))
            with open(f.name) as g:
                self.assertIn("# my comments stay", g.read())

    def test_a_new_folder_must_be_free_and_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(f"{tmp}/full/x")
            mount = config.Drive(name="G", remote="g:", mode="mount", local=f"{tmp}/g")
            other = config.Drive(name="P", remote="p:", mode="sync", local=f"{tmp}/p")
            self.assertEqual(drivesettings.check_folder(mount, f"{tmp}/new", [mount, other]), "")
            for bad in (f"{tmp}/full", f"{tmp}/p"):
                self.assertTrue(drivesettings.check_folder(mount, bad, [mount, other]), bad)


class PauseTests(unittest.TestCase):
    def test_resume_starts_only_what_pause_stopped(self):
        calls = []

        def systemctl(*args):
            calls.append(args)
            out = "cloudtray-a-sync.timer loaded active\n" if args[0] == "list-units" else ""
            return mock.Mock(stdout=out)

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "STATE_DIR", tmp), \
                mock.patch.object(pause, "_systemctl", systemctl):
            pause.pause_all()
            self.assertTrue(pause.is_paused())
            pause.pause_all()  # again, as after a reboot
            pause.resume_all()
            self.assertFalse(pause.is_paused())
        self.assertEqual([c for c in calls if c[0] == "start"], [("start", "cloudtray-a-sync.timer")])

    def test_speed_limit_is_saved_for_the_units(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "CONFIG_DIR", tmp):
            pause.set_limit("1M", [])
            with open(pause.limit_file()) as f:
                self.assertEqual(f.read(), "RCLONE_BWLIMIT=1M\n")
            self.assertEqual(pause.limit(), "1M")
            pause.set_limit("", [])
            self.assertEqual(pause.limit(), "")


SCRIPT = """
from PyQt6.QtWidgets import QApplication, QWidget, QScrollArea
from cloudtray import ui
app = QApplication([])
page = QWidget(); page.setMinimumHeight(3000)
area = ui.scrollable(page)
area.resize(500, 400); area.show(); app.processEvents()
assert area.verticalScrollBar().maximum() > 2000, "a tall page must scroll instead of being cut"
"""


class SmallScreenTests(unittest.TestCase):
    def test_tall_pages_scroll(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        result = subprocess.run([sys.executable, "-c", SCRIPT], cwd=root, capture_output=True, text=True,
                                env=dict(os.environ, QT_QPA_PLATFORM="offscreen"), timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr[-1500:])
