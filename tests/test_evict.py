import json
import os
import tempfile
import unittest
from unittest import mock

from cloudtray import actions, activity, config, units


class EvictTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.object(config, "STATE_DIR", tmp.name)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_removes_clean_files_and_keeps_pending_uploads(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "RCLONE_CACHE", tmp):
            for name, dirty in (("done", False), ("pending", True)):
                for kind, text in (("vfs", "data"), ("vfsMeta", json.dumps({"Dirty": dirty}))):
                    os.makedirs(f"{tmp}/{kind}/g{{x}}/dir", exist_ok=True)
                    with open(f"{tmp}/{kind}/g{{x}}/dir/{name}", "w") as f:
                        f.write(text)
            d = config.Drive(name="G", remote="g:", mode="mount", local=f"{tmp}/mnt")
            _freed, kept = actions.evict(d, ["dir"])
            self.assertEqual(kept, 1)
            self.assertEqual(os.listdir(f"{tmp}/vfs/g{{x}}/dir"), ["pending"])
            self.assertEqual(os.listdir(f"{tmp}/vfsMeta/g{{x}}/dir"), ["pending"])

    def test_mount_cache_limit_has_a_unit(self):
        d = config.Drive(name="G", remote="g:", mode="mount", local="/tmp/g", cache_size="5G")
        args = units.mount_args(d)
        self.assertEqual(args[args.index("--vfs-cache-max-size") + 1], "5000000000B")

    def test_activity_lists_newest_first(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "STATE_DIR", tmp):
            d = config.Drive(name="G", remote="g:", mode="mount", local="/tmp/g")
            activity.record(d, "downloaded", "a.pdf", 10)
            activity.record(d, "freed", "b.pdf", 20)
            lines = activity.recent(d)
        self.assertIn("b.pdf", lines[0])
        self.assertIn("a.pdf", lines[1])

    def test_convert_uploads_a_copy_only_for_google_documents(self):
        d = config.Drive(name="G", remote="g:", mode="mount", local="/tmp/g")
        for size, expected in ((-1, ["copyto", "copyto"]), (5, [])):
            calls = []

            def fake(_d, *args):
                calls.append(args)
                if args[0] == "copyto" and args[1].startswith("g:"):
                    open(args[2], "w").close()
                return mock.Mock(returncode=0, stdout=json.dumps({"Size": size}), stderr="")

            with mock.patch.object(actions, "_rclone", fake), mock.patch.object(actions, "notify"), \
                    mock.patch.object(activity, "record"), mock.patch.object(actions.downloads, "rc_call"), mock.patch.object(actions.downloads, "notify"):
                actions.convert(["/tmp/g/dir/a.pptx"], [d])
            self.assertEqual([c[0] for c in calls if c[0] != "lsjson"], expected)
            if size < 0:
                self.assertRegex([c for c in calls if c[0] == "copyto"][-1][-1], r"^g:dir/a \(editable\)\.pptx$")

    def test_replace_trashes_the_original_only_after_verifying(self):
        d = config.Drive(name="G", remote="g:", mode="mount", local="/tmp/g")
        for uploaded, expected in ((3, ["copyto", "copyto", "deletefile", "moveto"]), (1, ["copyto", "copyto"])):
            calls = []

            def fake(_d, *args):
                calls.append(args)
                if args[0] == "copyto" and args[1].startswith("g:"):
                    with open(args[2], "w") as f:
                        f.write("abc")
                size = -1 if args[-1] == "g:a.pptx" else uploaded
                return mock.Mock(returncode=0, stdout=json.dumps({"Size": size}), stderr="")

            with mock.patch.object(actions, "_rclone", fake), mock.patch.object(actions, "notify"), \
                    mock.patch.object(activity, "record"), mock.patch.object(actions.downloads, "rc_call"), mock.patch.object(actions.downloads, "notify"):
                actions.convert(["/tmp/g/a.pptx"], [d], replace=True, assume_yes=True)
            self.assertEqual([c[0] for c in calls if c[0] != "lsjson"], expected)

    def test_replace_keeps_a_readable_copy_when_the_original_cannot_be_deleted(self):
        d = config.Drive(name="G", remote="g:", mode="mount", local="/tmp/g")
        calls = []

        def fake(_d, *args):
            calls.append(args)
            if args[0] == "copyto" and args[1].startswith("g:"):
                with open(args[2], "w") as f:
                    f.write("abc")
            size = -1 if args[-1] == "g:a.pptx" else 3
            return mock.Mock(returncode=int(args[0] == "deletefile"), stdout=json.dumps({"Size": size}), stderr="403")

        with mock.patch.object(actions, "_rclone", fake), mock.patch.object(actions, "notify"), \
                mock.patch.object(activity, "record"), mock.patch.object(actions.downloads, "rc_call"), \
                mock.patch.object(actions.downloads, "notify"):
            actions.convert(["/tmp/g/a.pptx"], [d], replace=True, assume_yes=True)
        self.assertEqual(calls[-1][0], "moveto")
        self.assertRegex(calls[-1][-1], r"^g:a \(editable\)\.pptx$")

    def test_replacing_someone_elses_document_never_tries_to_delete_it(self):
        d = config.Drive(name="G", remote="g:", mode="mount", local="/tmp/g")
        with open(f"{config.STATE_DIR}/g.account", "w") as f:
            f.write("me@example.com")
        calls = []

        def fake(_d, *args):
            calls.append(args)
            if args[0] == "copyto" and args[1].startswith("g:"):
                open(args[2], "w").close()
            owner = "me@example.com" if "editable" in args[-1] else "other@example.com"
            return mock.Mock(returncode=0, stdout=json.dumps({"Size": -1, "Metadata": {"owner": owner}}), stderr="")

        with mock.patch.object(actions, "_rclone", fake), mock.patch.object(actions, "notify"), \
                mock.patch.object(activity, "record"), mock.patch.object(actions.downloads, "rc_call"), \
                mock.patch.object(actions.downloads, "notify"):
            actions.convert(["/tmp/g/a.pptx"], [d], replace=True, assume_yes=True)
        self.assertNotIn("deletefile", [c[0] for c in calls])
        self.assertIn("copyto", [c[0] for c in calls])

    def test_copying_a_link_never_changes_permissions_and_sharing_asks_first(self):
        d = config.Drive(name="G", remote="g:", mode="mount", local="/tmp/g", web="https://drive.google.com")
        calls, copied = [], []

        def fake(_d, *args):
            calls.append(args[0])
            return mock.Mock(returncode=0, stdout=json.dumps([{"Name": "a.pdf", "ID": "xyz"}]), stderr="")

        with mock.patch.object(actions, "_rclone", fake), mock.patch.object(actions, "notify"), \
                mock.patch.object(actions, "copy_to_clipboard", copied.append), \
                mock.patch.object(actions, "confirm", return_value=False):
            actions.link(["/tmp/g/a.pdf"], [d])
            actions.link(["/tmp/g/a.pdf"], [d], public=True)
        self.assertEqual(calls, ["lsjson"])
        self.assertEqual(copied, ["https://drive.google.com/open?id=xyz"])

    def test_view_on_web_opens_the_item_without_sharing_it(self):
        d = config.Drive(name="G", remote="g:", mode="mount", local="/tmp/g", web="https://drive.google.com")
        found = mock.Mock(returncode=0, stdout=json.dumps([{"Name": "a.pdf", "ID": "xyz"}]), stderr="")
        with mock.patch.object(actions, "_rclone", return_value=found) as rclone, \
                mock.patch.object(actions.subprocess, "Popen") as popen:
            actions.view_on_web(["/tmp/g/a.pdf"], [d])
        self.assertEqual(popen.call_args.args[0], ["xdg-open", "https://drive.google.com/open?id=xyz"])
        self.assertEqual([c.args[1] for c in rclone.call_args_list], ["lsjson"])

    def test_frees_space_when_the_cache_folder_has_no_hash_suffix(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "RCLONE_CACHE", tmp):
            for kind, text in (("vfs", "data"), ("vfsMeta", json.dumps({"Dirty": False}))):
                os.makedirs(f"{tmp}/{kind}/od")
                with open(f"{tmp}/{kind}/od/f", "w") as f:
                    f.write(text)
            d = config.Drive(name="O", remote="od:", mode="mount", local=f"{tmp}/mnt")
            actions.evict(d, ["f"])
            self.assertFalse(os.path.exists(f"{tmp}/vfs/od/f"))
