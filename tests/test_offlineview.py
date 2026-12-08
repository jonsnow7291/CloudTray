import os
import subprocess
import sys
import tempfile
import unittest

# widgets need their own process: other tests may already have started Qt without a GUI
SCRIPT = """
import os, sys
from PyQt6.QtWidgets import QApplication, QWidget
from cloudtray import config, offlineview
app = QApplication([])
tmp = sys.argv[1]
os.makedirs(tmp + "/copy/sub")
for name in ("a.txt", "b.txt", "sub/c.txt"):
    open(tmp + "/copy/" + name, "w").close()

class Panel(QWidget):
    state = "ok"
    d = config.Drive(name="C", remote="g:Folder/", mode="sync", local=tmp + "/copy")

mount = config.Drive(name="G", remote="g:", mode="mount", local=tmp + "/m")
view = offlineview.OfflineView([Panel()], mount)
root = view.roots[0]
names = lambda item: [item.child(i).text(0) for i in range(item.childCount())]
root.setExpanded(True)
root.child(0).setExpanded(True)
assert names(root) == ["sub", "a.txt", "b.txt"], names(root)
os.remove(tmp + "/copy/a.txt")  # freed from somewhere else
view.refresh()
assert names(root) == ["sub", "b.txt"], names(root)
assert root.child(0).isExpanded() and names(root.child(0)) == ["c.txt"]
os.remove(tmp + "/copy/sub/c.txt")
view.refresh()
assert names(root.child(0)) == []
"""


class OfflineViewTests(unittest.TestCase):
    def test_tree_follows_what_is_on_disk(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run([sys.executable, "-c", SCRIPT, tmp], cwd=root, capture_output=True, text=True,
                                    env=dict(os.environ, QT_QPA_PLATFORM="offscreen", CLOUDTRAY_CONFIG_DIR=tmp),
                                    timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr[-1500:])
