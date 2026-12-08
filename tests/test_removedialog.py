import os
import subprocess
import sys
import unittest

# widgets need their own process: other tests may already have started Qt without a GUI
SCRIPT = """
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication
from cloudtray import config, ui
app = QApplication([])
copy = config.Drive(name="C", remote="g:Folder/", mode="sync", local="/tmp/c")
proton = config.Drive(name="P", remote="p:", mode="sync", local="/tmp/p")

def accepted(d, check=None):
    dialog = ui.RemoveDialog(d)
    if check is not None:
        dialog.local.setChecked(check)
    QTimer.singleShot(0, dialog.accept)
    dialog.exec()   # the choice is read after the window has closed, like the panel does
    return dialog.delete_local()

assert accepted(copy) is True, "offline copies delete the local files by default"
assert accepted(copy, False) is False
assert accepted(proton) is False, "a whole cloud keeps them unless asked"
assert accepted(proton, True) is True, "ticking the box must be honoured"
"""


class RemoveDialogTests(unittest.TestCase):
    def test_the_delete_local_choice_survives_closing_the_dialog(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        result = subprocess.run([sys.executable, "-c", SCRIPT], cwd=root, capture_output=True, text=True,
                                env=dict(os.environ, QT_QPA_PLATFORM="offscreen"), timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr[-1500:])
