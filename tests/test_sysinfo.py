import subprocess
import unittest
from unittest import mock

from cloudtray import __version__, config, sysinfo


class SysInfoTests(unittest.TestCase):
    def test_rclone_version_is_read_from_the_first_line(self):
        out = subprocess.CompletedProcess([], 0, "rclone v1.66.0\n- os/version: arch\n", "")
        with mock.patch.object(sysinfo, "sh", return_value=out):
            self.assertEqual(sysinfo.rclone_version(), "1.66.0")

    def test_no_rclone_or_odd_output_gives_nothing_instead_of_failing(self):
        for out in (subprocess.CompletedProcess([], 1, "", ""), subprocess.CompletedProcess([], 0, "hello\n", "")):
            with mock.patch.object(sysinfo, "sh", return_value=out):
                self.assertEqual(sysinfo.rclone_version(), "")

    def test_the_distribution_comes_from_os_release(self):
        data = 'NAME="X"\nPRETTY_NAME="CachyOS Linux"\nID=cachyos\n'
        with mock.patch("builtins.open", mock.mock_open(read_data=data)):
            self.assertEqual(sysinfo.distribution(), "CachyOS Linux")

    def test_rows_and_text_for_a_report_hold_versions_and_nothing_personal(self):
        with mock.patch.dict("os.environ", {"XDG_CURRENT_DESKTOP": "KDE", "XDG_SESSION_TYPE": "wayland"}):
            found = sysinfo.rows(rclone="1.66.0")
        labels = [label for label, _ in found]
        self.assertEqual(labels, ["CloudTray", "rclone", "Python", "Interface", "System", "Desktop"])
        values = dict(found)
        self.assertEqual((values["CloudTray"], values["rclone"], values["Desktop"]), (__version__, "1.66.0", "KDE (wayland)"))
        text = sysinfo.text(found)
        self.assertIn("rclone: 1.66.0", text)
        self.assertNotIn(config.HOME, text)
        self.assertEqual(dict(sysinfo.rows(rclone=""))["rclone"], "—", "a missing rclone is shown, not hidden")


if __name__ == "__main__":
    unittest.main()
