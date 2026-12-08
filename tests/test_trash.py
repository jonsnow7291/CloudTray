import json
import tempfile
import unittest
from unittest import mock

from cloudtray import config, trash


class TrashTests(unittest.TestCase):
    def setUp(self):
        self.d = config.Drive(name="G", remote="g:", mode="mount", local="/tmp/g")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.object(config, "STATE_DIR", tmp.name)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_listing_hides_temporary_files(self):
        rows = [{"Path": p, "ID": p, "Size": 1, "ModTime": "2026-01-02T00:00:00Z"}
                for p in ("a/doc.pdf", ".~lock.doc#", ".Trash-1000/files/x", "a/.cloudtray-offline")]
        run = mock.Mock(return_value=mock.Mock(returncode=0, stdout=json.dumps(rows)))
        self.assertEqual([f["path"] for f in trash.listing(self.d, run)], ["a/doc.pdf"])

    def test_restore_copies_by_id_and_never_overwrites_or_untrashes(self):
        calls = []

        def run(_d, *args):
            calls.append(args)
            found = args[0] == "lsjson" and args[-1] == "g:a/doc.pdf"
            return mock.Mock(returncode=0 if found or args[0] != "lsjson" else 3, stdout="{}" if found else "")

        target = trash.restore(self.d, {"path": "a/doc.pdf", "id": "ID1"}, "restored", run)
        self.assertEqual(target, "a/doc (restored).pdf")
        self.assertEqual(calls[-1], ("backend", "copyid", "g:", "ID1", "g:a/doc (restored).pdf"))
        self.assertNotIn("untrash", str(calls))

    def test_restored_entries_leave_the_list(self):
        rows = [{"Path": "a.pdf", "ID": "ID1", "Size": 1, "ModTime": "2026-01-02T00:00:00Z"}]

        def run(_d, *args):
            return mock.Mock(returncode=3 if "--stat" in args else 0, stdout=json.dumps(rows))

        item = trash.listing(self.d, run)[0]
        trash.restore(self.d, item, "restored", run)
        self.assertEqual(trash.listing(self.d, run), [])
