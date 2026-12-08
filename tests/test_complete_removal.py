import os
import tempfile
import unittest
from unittest import mock

from cloudtray import config, removal


class CompleteRemovalTests(unittest.TestCase):
    def test_a_mount_folder_with_content_is_never_deleted_recursively(self):
        with tempfile.TemporaryDirectory() as tmp:
            local = f"{tmp}/Drive"
            os.makedirs(local)
            open(f"{local}/precious", "w").close()
            d = config.Drive(name="G", remote="g:", mode="mount", local=local)
            with mock.patch.object(removal, "_systemctl"), mock.patch.object(removal.config, "remove_drive"), \
                    mock.patch("cloudtray.integration.write_overlay_map"), mock.patch("cloudtray.places.update"):
                removal.remove(d, delete_local=True, say=lambda _m: None)
            self.assertTrue(os.path.exists(f"{local}/precious"))

    def test_completely_removes_dependents_and_stops_if_an_upload_fails(self):
        mount = config.Drive(name="G", remote="g:", mode="mount", local="/tmp/none")
        copy = config.Drive(name="C", remote="g:A/", mode="sync", local="/tmp")
        job = mock.Mock(encrypted=False)
        with mock.patch.object(removal, "dependents", return_value=([copy], [job])), \
                mock.patch.object(removal, "remove") as remove, mock.patch("cloudtray.backup.remove") as stop:
            with mock.patch.object(removal, "_systemctl", return_value=mock.Mock(returncode=1)):
                with self.assertRaises(removal.RemovalError):
                    removal.remove_completely(mount, say=lambda _m: None)
            remove.assert_not_called()
            stop.assert_not_called()
            with mock.patch.object(removal, "_systemctl", return_value=mock.Mock(returncode=0)):
                removal.remove_completely(mount, say=lambda _m: None)
        stop.assert_called_once_with(job)
        self.assertEqual([c.args[0] for c in remove.call_args_list], [copy, mount])
        self.assertTrue(remove.call_args_list[-1].kwargs["delete_remote"])
