import os
import tempfile
import unittest

from cloudtray import actions, config, integration, wizard


def drives():
    return [config.Drive(name="A", remote="a:", mode="mount", local="/tmp/nt/a"),
            config.Drive(name="B", remote="b:", mode="sync", local="/tmp/nt/b"),
            config.Drive(name="Nested", remote="n:", mode="sync", local="/tmp/nt/b/inner")]


class DriveForTests(unittest.TestCase):
    def test_resolution(self):
        d = drives()
        self.assertEqual(actions.drive_for("/tmp/nt/a/x/y", d)[1], ["x", "y"])
        self.assertEqual(actions.drive_for("/tmp/nt/b", d)[1], [])
        self.assertEqual(actions.drive_for("/tmp/nt/b/folder", d)[0].name, "B")
        self.assertEqual(actions.drive_for("/tmp/nt/b/inner/f", d)[0].name, "Nested")  # longest prefix wins
        self.assertIsNone(actions.drive_for("/tmp/nt/ab", d)[0])  # not a prefix match on partial names
        self.assertIsNone(actions.drive_for("/etc", d)[0])


class AppendDriveTests(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.toml")
            entry = dict(name='My "Cloud"', remote="my:", mode="sync", local="~/My Cloud", interval=30,
                         note="(a note)")
            self.assertEqual(config.append_drive(entry, path), "my")
            (d,) = config.load(path)
            self.assertEqual((d.name, d.interval, d.note), ('My "Cloud"', 30, "(a note)"))
            self.assertTrue(d.local.endswith("My Cloud") and not d.local.startswith("~"))
            with self.assertRaises(ValueError):
                config.append_drive(entry, path)

    def test_invalid_entry_not_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.toml")
            with self.assertRaises(ValueError):
                config.append_drive(dict(name="x", remote="x:", mode="bogus", local="/tmp/x"), path)
            self.assertFalse(os.path.exists(path))


class WizardHelpersTests(unittest.TestCase):
    def test_unique_name(self):
        self.assertEqual(wizard.unique_remote_name("gdrive", ["proton:"]), "gdrive")
        self.assertEqual(wizard.unique_remote_name("gdrive", ["gdrive:", "gdrive2:"]), "gdrive3")

    def test_create_command(self):
        google = wizard.BY_KEY["gdrive"]
        cmd = wizard.build_create_cmd(google, "g", {"client_id": "id", "client_secret": "sec"})
        self.assertEqual(cmd[:5], ["rclone", "config", "create", "g", "drive"])
        self.assertIn("client_id=id", cmd)
        self.assertIn("scope=drive", cmd)
        proton = wizard.BY_KEY["proton"]
        cmd = wizard.build_create_cmd(proton, "p", {"username": "u", "password": "pw", "2fa": ""})
        self.assertIn("username=u", cmd)
        self.assertFalse(any(c.startswith("2fa=") for c in cmd))  # empty 2FA is not sent

    def test_default_folder(self):
        self.assertEqual(wizard.default_folder("Proton Drive"), "~/ProtonDrive")


class IntegrationTests(unittest.TestCase):
    def test_menu_text(self):
        text = integration.render()
        self.assertIn("X-KDE-Submenu=CloudTray", text)
        self.assertIn("action free %F", text)
        self.assertIn("Name[es]=", text)


if __name__ == "__main__":
    unittest.main()


class RemoteLabelTests(unittest.TestCase):
    def test_label_tells_remotes_apart(self):
        label = wizard.remote_label("onedrive", "onedrive", "OneDrive", {"used": 5_000_000, "total": 5_000_000_000})
        for part in ("onedrive", "OneDrive", "5"):
            self.assertIn(part, label)
        self.assertNotEqual(wizard.remote_label("a", "drive", usage=False), wizard.remote_label("a", "drive"))


class UsableDriveTests(unittest.TestCase):
    def test_internal_drives_are_hidden_only_when_a_personal_one_exists(self):
        from cloudtray.rcloneconfig import auto_answer, usable_drives
        good = {"Value": "0123456789ABCDEF", "Help": "OneDrive (personal)"}
        junk = {"Value": "b!abc", "Help": "ODCMetadataArchive (personal)"}
        self.assertEqual(usable_drives([junk, good]), [good])
        self.assertEqual(auto_answer({"Option": {"Name": "config_driveid", "Examples": [junk, good]}}), good["Value"])
        self.assertEqual(usable_drives([good, {"Value": "b!w", "Help": "Docs (business)"}]),
                         [good, {"Value": "b!w", "Help": "Docs (business)"}])
        work = [{"Value": "b!one", "Help": "Documents (business)"}, {"Value": "b!two", "Help": "Site (business)"}]
        self.assertEqual(usable_drives(work), work)


class AbandonedLoginTests(unittest.TestCase):
    def test_only_wizard_logins_are_recognised(self):
        from cloudtray.rcloneconfig import is_login_attempt
        self.assertTrue(is_login_attempt(["/usr/bin/rclone", "config", "create", "od", "onedrive", "--non-interactive"]))
        for other in (["rclone", "mount", "g:", "/m"], ["rclone", "config", "create", "a", "drive"],
                      ["vim", "config", "create", "x", "--non-interactive"]):
            self.assertFalse(is_login_attempt(other), other)
