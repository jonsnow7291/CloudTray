import os
import tempfile
import unittest
from unittest import mock

from cloudtray import i18n


class LanguageTests(unittest.TestCase):
    def test_choice_wins_over_the_system_and_can_be_undone(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {"CLOUDTRAY_CONFIG_DIR": tmp, "LANG": "en_US.UTF-8", "LC_ALL": "",
                                             "LC_MESSAGES": ""}):
            self.assertEqual(i18n.language(), "en")
            i18n.choose_language("es")
            self.assertEqual(i18n.language(), "es")
            i18n.choose_language("")
            self.assertEqual(i18n.language(), "en")

    def test_both_languages_have_the_same_texts(self):
        self.assertEqual(set(i18n.EN) ^ set(i18n.ES), set())
