import os
import subprocess
import sys
import tempfile
import unittest

# widgets need their own process: other tests may already have started Qt without a GUI
SCRIPT = r'''
import time
from unittest import mock
from PyQt6.QtWidgets import QApplication, QMessageBox, QPushButton
from PyQt6.QtTest import QTest
app = QApplication([])
from cloudtray import backup, backupview, config, widgets
from cloudtray.i18n import t
widgets.ANIMATIONS = False
tmp = config.STATE_DIR
drives = [config.Drive(name="Drive", remote="gdrive:", mode="mount", local=tmp + "/m", web="https://drive.google.com")]
jobs = [backup.Backup(id="a", source=config.HOME + "/Docs/a", remote="gdrive:"),
        backup.Backup(id="b", source=config.HOME + "/Pics/b", remote="gdrive:", encrypted=True),
        backup.Backup(id="c", source=config.HOME + "/Work/c", remote="gdrive:"),
        backup.Backup(id="d", source=config.HOME + "/Misc/d", remote="gdrive:")]
now = int(time.time())
props = {"cloudtray-backup-a.service": {"ActiveState": "inactive", "ExecMainExitTimestamp": f"@{now - 7200}", "ExecMainStatus": "0"},
         "cloudtray-backup-b.service": {"ActiveState": "activating"},
         "cloudtray-backup-c.service": {"ActiveState": "inactive", "ExecMainExitTimestamp": f"@{now - 90000}", "ExecMainStatus": "1"},
         "cloudtray-backup-d.service": {"ActiveState": "inactive"}}
state = {"jobs": jobs, "on": set()}
with mock.patch.object(backup, "load", side_effect=lambda: list(state["jobs"])), \
     mock.patch.object(backupview, "sd_show", side_effect=lambda unit, *a: props[unit]), \
     mock.patch.object(backupview.instant, "InstantSync"), \
     mock.patch.object(backupview.instant, "enabled", side_effect=lambda target: target.id in state["on"]), \
     mock.patch.object(backupview.instant, "set_enabled") as set_enabled, \
     mock.patch.object(backupview.instant, "is_big", return_value=False):
    view = backupview.BackupView(drives); view.resize(520, 700); view.show(); app.processEvents()
    assert list(view.cards) == ["a", "b", "c", "d"] and view.empty.isHidden(), "one card per backup"
    pills = {i: (c.pill.icon_name, c.pill.text()) for i, c in view.cards.items()}
    assert pills["a"][0] == "check" and pills["b"] == ("sync", t("in_progress")) and pills["c"] == ("alert", t("last_error")) \
        and pills["d"] == ("clock", t("b_never")), pills
    assert view.cards["b"].b_open.text() == t("b_recover_this") and view.cards["a"].b_open.text() == t("b_open"), "encrypted: recover, not open"
    assert view.cards["b"].path.full.endswith("Drive") and "Pics/b" in view.cards["b"].path.full
    first = view.cards["a"]
    # refreshing keeps the same cards (nothing flickers under the pointer) and follows the data
    props["cloudtray-backup-b.service"] = {"ActiveState": "inactive", "ExecMainExitTimestamp": f"@{now - 5}", "ExecMainStatus": "0"}
    view.refresh()
    assert view.cards["a"] is first and view.cards["b"].pill.icon_name == "check"
    state["jobs"] = [j for j in jobs if j.id != "c"]; view.refresh()
    assert list(view.cards) == ["a", "b", "d"], "a backup that is gone loses its card"
    assert [view.cards[i] for i in view.cards] == [view.list.itemAt(n).widget() for n in range(3)], "in the same order"
    # the toggle belongs to its own backup
    view.cards["d"].on_save.setChecked(True)
    assert set_enabled.call_args.args[0].id == "backup-d" and set_enabled.call_args.args[1] is True
    state["on"] = {"backup-a"}; view.refresh()
    assert view.cards["a"].on_save.isChecked() and not view.cards["d"].on_save.isChecked()
    # buttons act on their own backup
    with mock.patch.object(backupview.QProcess, "startDetached") as start:
        view.cards["a"].b_run.click()
    assert start.call_args.args[1][-1] == "cloudtray-backup-a.service"
    with mock.patch.object(backupview.QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes), \
         mock.patch.object(backup, "remove") as remove:
        view.cards["d"].b_remove.click()
    assert remove.call_args.args[0].id == "d"
    # nothing to back up yet
    state["jobs"] = []; view.refresh()
    assert not view.cards and view.empty.isVisible()
    # without a mounted cloud there is nowhere to back up to
    nowhere = backupview.BackupView([config.Drive(name="P", remote="p:", mode="sync", local=tmp + "/p")])
    assert not nowhere.b_add.isEnabled() and not nowhere.b_recover.isEnabled()
print("ok")
'''


class BackupViewTests(unittest.TestCase):
    def test_one_card_per_backup_that_follows_the_data(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, QT_QPA_PLATFORM="offscreen", CLOUDTRAY_STATE_DIR=tmp + "/state",
                       CLOUDTRAY_CONFIG_DIR=tmp + "/config", LC_ALL="en_US.UTF-8")
            result = subprocess.run([sys.executable, "-c", SCRIPT], cwd=root, capture_output=True, text=True,
                                    env=env, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr[-2500:])
        self.assertIn("ok", result.stdout)


if __name__ == "__main__":
    unittest.main()
