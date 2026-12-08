import os
import tempfile
import unittest
from unittest import mock

from cloudtray import config, welcome


class WelcomeTests(unittest.TestCase):
    def test_the_window_opens_by_itself_only_once_and_only_without_clouds(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "STATE_DIR", tmp):
            with mock.patch.object(config, "load", return_value=["a drive"]):
                self.assertFalse(welcome.first_launch_pending())
                self.assertFalse(os.path.exists(f"{tmp}/welcomed"))
            with mock.patch.object(config, "load", return_value=[]):
                self.assertTrue(welcome.first_launch_pending())
                self.assertFalse(welcome.first_launch_pending())
