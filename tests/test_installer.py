import os
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def usage_line(locale, chosen=None):
    """First line of `install.sh --help`, as seen with a locale and, maybe, a language chosen inside the app."""
    with tempfile.TemporaryDirectory() as conf:
        if chosen:
            os.makedirs(f"{conf}/cloudtray")
            with open(f"{conf}/cloudtray/language", "w") as f:
                f.write(chosen)
        env = {"PATH": os.environ["PATH"], "HOME": conf, "XDG_CONFIG_HOME": conf, "LANG": locale, "LC_ALL": ""}
        out = subprocess.run(["bash", os.path.join(ROOT, "install.sh"), "--help"], capture_output=True, text=True,
                             env=env, timeout=30)
    return out.stdout.splitlines()[0]


class InstallerTests(unittest.TestCase):
    def test_messages_follow_the_system_language(self):
        self.assertTrue(usage_line("es_CO.UTF-8").startswith("Uso:"))
        self.assertTrue(usage_line("en_US.UTF-8").startswith("Usage:"))
        self.assertTrue(usage_line("fr_FR.UTF-8").startswith("Usage:"), "anything else gets English")

    def test_the_language_chosen_in_the_app_wins(self):
        self.assertTrue(usage_line("es_CO.UTF-8", "en").startswith("Usage:"))
        self.assertTrue(usage_line("en_US.UTF-8", "es").startswith("Uso:"))

    def test_the_script_is_valid_bash(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(ROOT, "install.sh")]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
