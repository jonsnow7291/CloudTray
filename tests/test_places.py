import tempfile
import unittest
import xml.etree.ElementTree as ET

from cloudtray import places

SAMPLE = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE xbel>
<xbel xmlns:bookmark="http://www.freedesktop.org/standards/desktop-bookmarks">
 <bookmark href="file:///home/u">
  <title>Home</title>
 </bookmark>
</xbel>
"""


class PlacesTests(unittest.TestCase):
    def test_add_and_remove_leave_the_rest_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = f"{tmp}/places.xbel"
            with open(path, "w") as f:
                f.write(SAMPLE)
            self.assertTrue(places.add("/home/u/My Drive-offline", "A & B", path))
            self.assertFalse(places.add("/home/u/My Drive-offline", "A & B", path))
            titles = [b.findtext("title") for b in ET.parse(path).getroot().findall("bookmark")]
            self.assertEqual(titles, ["Home", "A & B"])
            self.assertTrue(places.remove("/home/u/My Drive-offline", path))
            with open(path) as f:
                self.assertEqual(f.read(), SAMPLE)
