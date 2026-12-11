import ast
import collections
import os
import unittest

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cloudtray", "i18n.py")


def tables():
    out = {}
    for node in ast.parse(open(PATH, encoding="utf-8").read()).body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict) and isinstance(node.targets[0], ast.Name):
            out[node.targets[0].id] = [k.value for k in node.value.keys if isinstance(k, ast.Constant)]
    return out


class KeyTests(unittest.TestCase):
    def test_no_key_is_written_twice_because_the_last_one_silently_wins(self):
        for name, keys in tables().items():
            self.assertEqual([k for k, n in collections.Counter(keys).items() if n > 1], [], name)

    def test_both_languages_have_the_same_texts(self):
        found = tables()
        self.assertEqual(set(found["EN"]) ^ set(found["ES"]), set())


if __name__ == "__main__":
    unittest.main()
