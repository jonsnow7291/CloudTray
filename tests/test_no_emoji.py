import glob
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# emoji and pictographs: the arrows, checks, clouds... of the interface are drawn icons that take the theme's color
PICTOGRAPHS = re.compile("[\U0001F000-\U0001FAFF←-⇿⌀-⏿■-◿☀-➿⤀-⥿⬀-⯿️]")


class NoEmojiTests(unittest.TestCase):
    def test_the_interface_uses_no_emoji(self):
        offenders = []
        for path in sorted(glob.glob(f"{ROOT}/cloudtray/*.py")):
            with open(path, encoding="utf-8") as f:
                for n, line in enumerate(f, 1):
                    found = PICTOGRAPHS.findall(line)
                    if found:
                        offenders.append(f"{os.path.basename(path)}:{n}: {''.join(found)}")
        self.assertEqual(offenders, [], "use a line icon from assets/icons instead")


if __name__ == "__main__":
    unittest.main()
