import http.server
import json
import os
import socketserver
import tempfile
import threading
import unittest
from unittest import mock

from cloudtray import config, downloads, i18n, util


def row(name, size, pct, speed=1_000_000, eta=5):
    return dict(name=name, size=size, bytes=size * pct // 100, percentage=pct, speed=speed, eta=eta)


class NotifyTrackerTests(unittest.TestCase):
    def test_waits_before_notifying_and_skips_small_files(self):
        tr = downloads.NotifyTracker(min_size=2_000_000, after=2.0)
        self.assertEqual(tr.step([row("big", 50_000_000, 5), row("tiny", 100_000, 50)], now=100.0), [])
        self.assertEqual(tr.step([row("big", 50_000_000, 20), row("tiny", 100_000, 90)], now=101.0), [])
        acts = tr.step([row("big", 50_000_000, 40), row("tiny", 100_000, 100)], now=102.5)
        self.assertEqual([(a[0], a[1]) for a in acts], [("update", "big")])      # tiny never notifies

    def test_done_only_for_notified_transfers(self):
        tr = downloads.NotifyTracker(min_size=1, after=0)
        tr.step([row("a", 5_000_000, 50), row("quick", 5_000_000, 10)], now=1.0)
        self.assertEqual([(a[0], a[1]) for a in tr.step([], now=2.0)], [("done", "a"), ("done", "quick")])
        self.assertEqual(tr.step([], now=3.0), [])

    def test_never_notified_does_not_get_done(self):
        tr = downloads.NotifyTracker(min_size=10_000_000, after=0)
        tr.step([row("small", 5_000_000, 50)], now=1.0)
        self.assertEqual(tr.step([], now=2.0), [])


class DescribeTests(unittest.TestCase):
    def test_text(self):
        with mock.patch.object(util, "language", return_value="en"), mock.patch.object(i18n, "_TABLE", i18n.EN):
            text = downloads.describe(row("x", 25_000_000, 40, speed=4_000_000, eta=3))
        self.assertIn("10.0 MB / 25.0 MB", text)
        self.assertIn("4.0 MB/s", text)


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))  # like rclone, consume the request body
        body = json.dumps({"transferring": [{"name": "f.bin", "size": 100, "bytes": 25, "percentage": 25,
                                             "speed": 10.5, "eta": 7}]}).encode()
        self.send_response(200 if self.path == "/core/stats" else 404)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class _UnixServer(socketserver.UnixStreamServer):
    def get_request(self):
        request, _ = super().get_request()
        return request, ("local", 0)


class RcClientTests(unittest.TestCase):
    def test_reads_transfers_over_unix_socket(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "rc.sock")
            server = _UnixServer(path, _Handler)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            os.environ["XDG_RUNTIME_DIR"] = tmp
            try:
                d = config.Drive(name="T", remote="rc:", mode="mount", local="/tmp/rc")
                os.rename(path, d.rc_socket) if d.rc_socket != path else None
                rows = downloads.transfers(d)
            finally:
                server.shutdown()
                os.environ.pop("XDG_RUNTIME_DIR", None)
        self.assertEqual(rows, [dict(name="f.bin", size=100, bytes=25, percentage=25, speed=10.5, eta=7, upload=False)])

    def test_missing_socket_is_empty_not_an_error(self):
        d = config.Drive(name="T", remote="nosuch:", mode="mount", local="/tmp/x")
        self.assertEqual(downloads.transfers(d), [])


if __name__ == "__main__":
    unittest.main()
