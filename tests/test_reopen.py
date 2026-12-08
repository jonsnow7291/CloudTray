import os
import subprocess
import sys
import unittest

# widgets need their own process: other tests may already have started Qt without a GUI
SCRIPT = """
from PyQt6.QtWidgets import QApplication, QTabWidget, QWidget
from cloudtray import ui
app = QApplication([])
window = QWidget()
window.tabs = QTabWidget()
switcher = ui.Switcher([("a", QWidget()), ("b", QWidget())])
window.tabs.addTab(QWidget(), "one")
window.tabs.addTab(switcher, "two")
window.tabs.setCurrentIndex(1)
switcher.setCurrentIndex(1)
assert ui.Window.place(window) == "1:1"
window.tabs.setCurrentIndex(0)
switcher.setCurrentIndex(0)
ui.Window.go_to(window, "1:1")
assert ui.Window.place(window) == "1:1"
for gone in ("1:5", "9:0", "junk"):
    ui.Window.go_to(window, gone)
assert window.tabs.currentIndex() == 1
"""


class ReopenTests(unittest.TestCase):
    def test_comes_back_to_the_same_tab_and_view(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        result = subprocess.run([sys.executable, "-c", SCRIPT], cwd=root, capture_output=True, text=True,
                                env=dict(os.environ, QT_QPA_PLATFORM="offscreen"), timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr[-1500:])
