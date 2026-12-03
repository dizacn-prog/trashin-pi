"""Tests for sync_client.py using a fake web server. No hardware needed.

    python test_sync_client.py
"""

import json
import tempfile
import threading
import unittest

from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from sync_client import EventUploader


class FakeServer:
    """Mimics api/events.php: it answers with whatever `mode` says."""

    def __init__(self):

        self.mode = "ok"
        self.received = []
        self.headers_seen = []
        outer = self

        class Handler(BaseHTTPRequestHandler):

            def log_message(self, *args):
                pass

            def _send(self, status, body):
                raw = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                if self.path == "/api/ping.php":
                    outer.headers_seen.append(dict(self.headers))
                    if outer.mode == "401":
                        return self._send(401, {"status": "error", "error": "invalid_credentials"})
                    return self._send(200, {"status": "ok", "kiosk_code": "TRASH-IN-001", "kiosk_name": "Main Kiosk"})
                self._send(404, {})

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length))
                outer.headers_seen.append(dict(self.headers))

                mode = outer.mode
                if mode == "ok":
                    outer.received.append(body)
                    return self._send(201, {"status": "ok", "transaction_id": len(outer.received)})
                if mode == "duplicate":
                    return self._send(200, {"status": "duplicate"})
                if mode == "401":
                    return self._send(401, {"status": "error", "error": "invalid_credentials"})
                if mode == "403":
                    return self._send(403, {"status": "error", "error": "kiosk_disabled"})
                if mode == "422":
                    return self._send(422, {"status": "error", "error": "invalid_category"})
                if mode == "500":
                    return self._send(500, {"status": "error", "error": "server_error"})

        self.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def make_event(n=1):
    return {
        "event_id": f"evt-{n:03d}",
        "kiosk_code": "TRASH-IN-001",
        "category_key": "plastic_bottle",
        "weight_before": 0.0,
        "weight_after": 0.35,
        "bottle_count": None,
        "measurement_status": "provisional",
        "confidence": 0.93,
        "completed_at": "2026-12-04T02:00:00+00:00",
    }


class UploaderTests(unittest.TestCase):

    def setUp(self):
        self.server = FakeServer()
        self.tmp = tempfile.TemporaryDirectory()
        self.outbox = Path(self.tmp.name) / "outbox"
        self.uploaders = []

    def tearDown(self):
        for uploader in self.uploaders:
            uploader.close()
        self.server.stop()
        self.tmp.cleanup()

    def uploader(self, url=None, key="tk_secret", **kwargs):
        u = EventUploader(
            url or self.server.url, "TRASH-IN-001", key,
            outbox_dir=self.outbox, timeout=2,
            initial_backoff=0.05, max_backoff=0.2, idle_poll=0.2, **kwargs,
        )
        self.uploaders.append(u)
        return u

    def rejected(self):
        return list((self.outbox / "rejected").glob("*.json"))

    def test_success_is_uploaded_and_removed(self):
        u = self.uploader()
        u.enqueue(make_event(1))
        self.assertTrue(u.flush(5))
        self.assertEqual([e["event_id"] for e in self.server.received], ["evt-001"])
        self.assertEqual(self.server.received[0]["category_key"], "plastic_bottle")

    def test_sends_kiosk_headers(self):
        u = self.uploader()
        u.enqueue(make_event(1))
        u.flush(5)
        headers = {k.lower(): v for k, v in self.server.headers_seen[0].items()}
        self.assertEqual(headers["x-kiosk-code"], "TRASH-IN-001")
        self.assertEqual(headers["x-kiosk-key"], "tk_secret")
        self.assertEqual(headers["content-type"], "application/json")
        self.assertIn("trash-in", headers["user-agent"].lower())

    def test_duplicate_answer_counts_as_done(self):
        self.server.mode = "duplicate"
        u = self.uploader()
        u.enqueue(make_event(1))
        self.assertTrue(u.flush(5))

    def test_wrong_key_keeps_event_and_does_not_drop_it(self):
        self.server.mode = "401"
        u = self.uploader()
        u.enqueue(make_event(1))
        self.assertFalse(u.flush(1.0))
        self.assertEqual(u.pending(), 1)
        self.assertEqual(self.rejected(), [])

    def test_disabled_kiosk_keeps_event(self):
        self.server.mode = "403"
        u = self.uploader()
        u.enqueue(make_event(1))
        self.assertFalse(u.flush(1.0))
        self.assertEqual(u.pending(), 1)

    def test_invalid_event_is_moved_aside_and_does_not_block_queue(self):
        self.server.mode = "422"
        u = self.uploader()
        u.enqueue(make_event(1))
        u.flush(5)
        self.assertEqual(len(self.rejected()), 1)
        self.server.mode = "ok"
        u.enqueue(make_event(2))
        self.assertTrue(u.flush(5))
        self.assertEqual([e["event_id"] for e in self.server.received], ["evt-002"])

    def test_server_error_then_recovery_keeps_order(self):
        self.server.mode = "500"
        u = self.uploader()
        for n in (1, 2, 3):
            u.enqueue(make_event(n))
        self.assertFalse(u.flush(0.6))
        self.assertEqual(u.pending(), 3)
        self.server.mode = "ok"
        self.assertTrue(u.flush(8))
        self.assertEqual([e["event_id"] for e in self.server.received],
                         ["evt-001", "evt-002", "evt-003"])

    def test_offline_then_online(self):
        port = self.server.port
        self.server.stop()
        u = self.uploader(url=f"http://127.0.0.1:{port}")
        u.enqueue(make_event(1))
        self.assertFalse(u.flush(0.6))
        self.assertEqual(u.pending(), 1)
        # Bring a server up on the same port.
        revived = FakeServer.__new__(FakeServer)
        FakeServer.__init__(revived)
        u.api_url = revived.url
        try:
            self.assertTrue(u.flush(8))
            self.assertEqual(len(revived.received), 1)
        finally:
            revived.stop()
            self.server = revived

    def test_events_survive_a_restart(self):
        first = self.uploader(auto_start=False)
        first.enqueue(make_event(1))
        first.enqueue(make_event(2))
        second = self.uploader()
        self.assertTrue(second.flush(5))
        self.assertEqual(len(self.server.received), 2)

    def test_unconfigured_keeps_events_and_sends_nothing(self):
        u = self.uploader(key="")
        u.enqueue(make_event(1))
        self.assertFalse(u.flush(0.6))
        self.assertEqual(self.server.received, [])
        ok, message = u.ping()
        self.assertFalse(ok)
        self.assertIn("Not configured", message)

    def test_ping(self):
        u = self.uploader()
        ok, message = u.ping()
        self.assertTrue(ok)
        self.assertIn("Main Kiosk", message)
        self.server.mode = "401"
        ok, message = u.ping()
        self.assertFalse(ok)
        self.assertIn("rejected", message)

    def test_ping_unreachable(self):
        port = self.server.port
        self.server.stop()
        u = self.uploader(url=f"http://127.0.0.1:{port}")
        ok, message = u.ping()
        self.assertFalse(ok)
        self.assertIn("unreachable", message)

    def test_corrupt_file_is_set_aside(self):
        u = self.uploader(auto_start=False)
        (self.outbox / "00000000000000000001_bad.json").write_text("{not json")
        u.enqueue(make_event(1))
        u.start()
        self.assertTrue(u.flush(5))
        self.assertEqual(len(self.rejected()), 1)
        self.assertEqual(len(self.server.received), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
