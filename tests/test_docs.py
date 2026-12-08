import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class DocumentationTests(unittest.TestCase):
    def test_readmes_are_complete_and_their_local_links_work(self):
        for name in ("README.md", "README.es.md"):
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                text = f.read()
            self.assertGreater(text.count("\n## "), 10, f"{name} lost its sections")
            for a, b in re.findall(r'\]\(([^)]+)\)|src="([^"]+)"', text):
                target = (a or b).split("#")[0]
                if target and "://" not in target:
                    self.assertTrue(os.path.exists(os.path.join(ROOT, target)), f"{name}: broken link {target}")
