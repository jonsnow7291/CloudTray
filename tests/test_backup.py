import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

from cloudtray import backup, config


class BackupTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(backup.downloads, "notify", return_value=1)
        self.notify = patcher.start()
        self.addCleanup(patcher.stop)

    def test_only_old_folders_made_by_cloudtray_are_pruned(self):
        now = time.mktime(time.strptime("2026-03-01_000000", backup.STAMP))
        names = ["2026-01-01_120000/", "2026-02-27_120000/", "my own folder/", "2020/"]
        self.assertEqual(backup.old_versions(names, 30, now), ["2026-01-01_120000"])

    def test_refuses_cloud_folders_and_the_whole_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(f"{tmp}/Drive/sub")
            d = config.Drive(name="G", remote="g:", mode="mount", local=f"{tmp}/Drive")
            for bad in (f"{tmp}/Drive", f"{tmp}/Drive/sub", tmp, config.HOME):
                with self.assertRaises(backup.BackupError, msg=bad):
                    backup.check_source(bad, [d])

    @unittest.skipUnless(shutil.which("rclone"), "needs rclone")
    def test_changes_and_deletions_keep_the_previous_version(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "STATE_DIR", f"{tmp}/state"), \
                mock.patch.dict(os.environ, {"RCLONE_CONFIG": os.devnull}):
            source, cloud = f"{tmp}/src", f"{tmp}/cloud/"
            os.makedirs(source)
            for name in ("a.txt", "b.txt"):
                with open(f"{source}/{name}", "w") as f:
                    f.write("one")
            b = backup.Backup("src", source, f":local:{cloud}")
            backup.run(b)
            with open(f"{source}/a.txt", "w") as f:
                f.write("two, longer")
            os.remove(f"{source}/b.txt")
            backup.run(b)
            base = b.destination.split(":local:")[1]
            with open(f"{base}/current/a.txt") as f:
                self.assertEqual(f.read(), "two, longer")
            version = f"{base}/versions/{os.listdir(f'{base}/versions')[0]}"
            self.assertEqual(sorted(os.listdir(version)), ["a.txt", "b.txt"])

    def test_destination_is_the_default_unless_another_folder_is_chosen(self):
        default = backup.Backup("docs", "/x/docs", "g:")
        self.assertEqual(default.destination, f"g:{backup.default_folder()}/docs")
        self.assertEqual(backup.Backup("docs", "/x/docs", "g:", folder="Mine/Backups").destination, "g:Mine/Backups/docs")
        self.assertEqual(backup.clean_folder(f"/{backup.default_folder()}/"), "")
        self.assertEqual(backup.clean_folder(" a//b/ "), "a/b")
        with self.assertRaises(backup.BackupError):
            backup.clean_folder("a/../../b")

    @unittest.skipUnless(shutil.which("rclone"), "needs rclone")
    def test_encrypted_backup_is_unreadable_in_the_cloud_and_recoverable(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "STATE_DIR", f"{tmp}/state"), \
                mock.patch.dict(os.environ, {"RCLONE_CONFIG": f"{tmp}/rclone.conf"}):
            source = f"{tmp}/src"
            os.makedirs(source)
            with open(f"{source}/secret.txt", "w") as f:
                f.write("top secret words")
            b = backup.Backup("src", source, f":local:{tmp}/cloud/", encrypted=True)
            backup._create_crypt(b, "correct horse battery")
            with open(f"{tmp}/rclone.conf") as f:
                self.assertNotIn("correct horse", f.read())
            backup.run(b)
            for folder, dirs, files in os.walk(f"{tmp}/cloud"):
                for name in files:
                    self.assertNotIn("secret", name)
                    with open(f"{folder}/{name}", "rb") as f:
                        self.assertNotIn(b"top secret", f.read())
            backup.restore(b, f"{tmp}/back")
            with open(f"{tmp}/back/secret.txt") as f:
                self.assertEqual(f.read(), "top secret words")

    def test_short_passwords_are_rejected(self):
        with self.assertRaises(backup.BackupError):
            backup._create_crypt(backup.Backup("x", "/x", "g:", encrypted=True), "123")

    @unittest.skipUnless(shutil.which("rclone"), "needs rclone")
    def test_recover_needs_only_the_folder_and_the_password(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "STATE_DIR", f"{tmp}/state"), \
                mock.patch.dict(os.environ, {"RCLONE_CONFIG": f"{tmp}/rclone.conf"}):
            os.makedirs(f"{tmp}/src")
            with open(f"{tmp}/src/secret.txt", "w") as f:
                f.write("top secret words")
            b = backup.Backup("src", f"{tmp}/src", f":local:{tmp}/cloud/", encrypted=True)
            backup._create_crypt(b, "correct horse battery")
            backup.run(b)
            os.remove(f"{tmp}/rclone.conf")  # a new computer knows nothing
            with self.assertRaises(backup.BackupError):
                backup.recover(b.cloud_path, "wrong password!", f"{tmp}/no")
            self.assertFalse(os.path.exists(f"{tmp}/no"))
            backup.recover(b.cloud_path, "correct horse battery", f"{tmp}/back")
            with open(f"{tmp}/back/secret.txt") as f:
                self.assertEqual(f.read(), "top secret words")
            self.assertFalse(os.path.exists(f"{tmp}/rclone.conf"))

    @unittest.skipUnless(shutil.which("rclone"), "needs rclone")
    def test_another_password_cannot_start_on_top_of_an_existing_backup(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "STATE_DIR", f"{tmp}/state"), \
                mock.patch.dict(os.environ, {"RCLONE_CONFIG": f"{tmp}/rclone.conf"}):
            os.makedirs(f"{tmp}/src")
            with open(f"{tmp}/src/a.txt", "w") as f:
                f.write("x")
            b = backup.Backup("src", f"{tmp}/src", f":local:{tmp}/cloud/", encrypted=True)
            backup._create_crypt(b, "first password")
            self.assertFalse(backup._holds_other_files(b))  # empty folder
            backup.run(b)
            self.assertFalse(backup._holds_other_files(b))  # same password
            backup._create_crypt(b, "second password")
            self.assertTrue(backup._holds_other_files(b))

    @unittest.skipUnless(shutil.which("rclone"), "needs rclone")
    def test_first_backup_shows_progress_and_the_next_quick_one_does_not(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "STATE_DIR", f"{tmp}/state"), \
                mock.patch.dict(os.environ, {"RCLONE_CONFIG": os.devnull, "XDG_RUNTIME_DIR": tmp}):
            os.makedirs(f"{tmp}/src")
            with open(f"{tmp}/src/a.txt", "w") as f:
                f.write("x")
            b = backup.Backup("src", f"{tmp}/src", f":local:{tmp}/cloud/")
            backup.run(b)
            self.assertGreaterEqual(self.notify.call_count, 2)  # start and end
            self.assertTrue(self.notify.call_args.kwargs["final"])
            self.notify.reset_mock()
            backup.run(b)
            self.notify.assert_not_called()

    def test_progress_text(self):
        self.assertEqual(backup.progress({})[0], 0)
        pct, text = backup.progress({"bytes": 50, "totalBytes": 200, "speed": 10, "eta": 15})
        self.assertEqual(pct, 25)
        self.assertIn("/", text)

    @unittest.skipUnless(shutil.which("rclone"), "needs rclone")
    def test_backup_works_without_a_runtime_directory(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "STATE_DIR", f"{tmp}/state"), \
                mock.patch.dict(os.environ, {"RCLONE_CONFIG": os.devnull, "XDG_RUNTIME_DIR": f"{tmp}/missing"}):
            os.makedirs(f"{tmp}/src")
            with open(f"{tmp}/src/a.txt", "w") as f:
                f.write("x")
            backup.run(backup.Backup("src", f"{tmp}/src", f":local:{tmp}/cloud/"))
            self.assertTrue(os.path.exists(f"{tmp}/state/backup-src.ok"))
