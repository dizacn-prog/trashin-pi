"""Uploads finished sorts to the TRASH-In web API.

This module has ONE job: take events from the sorter, keep them safe on
disk, and deliver them to the web system until the server accepts them.

How it works
------------
* enqueue() writes the event to outbox/ as one small JSON file (atomic).
  That is all the sorter waits for, so sorting never depends on Wi-Fi.
* A background thread sends the oldest file first to POST /api/events.php.
* The server answer decides what happens to the file:

    200 / 201          saved (or already saved)   -> file deleted
    401 / 403          wrong or disabled kiosk    -> file kept, retried later
    400/409/413/422    server refuses this event  -> moved to outbox/rejected/
    network, 5xx, ...  server unreachable         -> file kept, retried later

  Events are never sent twice by mistake: the server ignores a repeated
  event_id, so retrying is always safe.

Only the Python standard library is used (no extra pip packages).
"""

import json
import os
import threading
import time
import urllib.error
import urllib.request

from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
OUTBOX_DIR = BASE_DIR / "outbox"

EVENTS_PATH = "/api/events.php"
PING_PATH = "/api/ping.php"

# Server says "this event is permanently unacceptable": do not block the queue.
REJECT_STATUSES = {400, 409, 413, 422}
# Server says "these credentials are not accepted (yet)": keep the events.
AUTH_STATUSES = {401, 403}
SUCCESS_STATUSES = {200, 201}


def _log(message):
    print(f"[sync] {message}", flush=True)


class EventUploader:

    def __init__(
        self,
        api_url,
        kiosk_code,
        kiosk_key,
        outbox_dir=OUTBOX_DIR,
        timeout=10,
        initial_backoff=2.0,
        max_backoff=60.0,
        idle_poll=30.0,
        auto_start=True,
    ):

        self.api_url = (api_url or "").rstrip("/")
        self.kiosk_code = kiosk_code
        self.kiosk_key = kiosk_key

        self.outbox_dir = Path(outbox_dir)
        self.rejected_dir = self.outbox_dir / "rejected"

        self.timeout = timeout
        self.initial_backoff = initial_backoff
        self.max_backoff = max_backoff
        self.idle_poll = idle_poll

        self.outbox_dir.mkdir(parents=True, exist_ok=True)
        self.rejected_dir.mkdir(parents=True, exist_ok=True)

        # Leftovers of a write that was interrupted by a power cut.
        for stale in self.outbox_dir.glob("*.tmp"):
            try:
                stale.unlink()
            except OSError:
                pass

        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread = None
        self._last_problem = None

        if self.api_url.startswith("http://") and not self._is_local_url():
            _log(
                "WARNING: API URL is plain http://. The kiosk key "
                "would travel unencrypted; use https:// in production."
            )

        if auto_start:
            self.start()

    # -------------------------------------------------
    # PUBLIC API
    # -------------------------------------------------

    @property
    def configured(self):
        return bool(self.api_url and self.kiosk_code and self.kiosk_key)

    def enqueue(self, event):
        """Store one finished sort. Fast, local, never touches the network."""

        event_id = str(event["event_id"])

        name = f"{time.time_ns():020d}_{event_id}.json"
        final_path = self.outbox_dir / name
        temp_path = self.outbox_dir / (name + ".tmp")

        with open(temp_path, "w", encoding="utf-8") as file:
            json.dump(event, file)
            file.flush()
            os.fsync(file.fileno())

        os.replace(temp_path, final_path)

        self._wake.set()

        return final_path

    def pending(self):
        return len(self._queued_files())

    def ping(self):
        """Ask the server whether this kiosk code + key are accepted."""

        if not self.configured:
            return False, (
                "Not configured: set TRASHIN_API_URL and "
                "TRASHIN_KIOSK_KEY in .env"
            )

        status, body = self._request("GET", PING_PATH)

        if status == 200:
            name = body.get("kiosk_name") or self.kiosk_code
            return True, f"Server accepted kiosk {self.kiosk_code} ({name})"

        if status in AUTH_STATUSES:
            return False, (
                f"Server rejected kiosk {self.kiosk_code} "
                f"(HTTP {status}: {body.get('error', 'unknown')}). "
                "Check the Kiosk ID and key on the website."
            )

        if status is None:
            return False, (
                f"Server unreachable ({body.get('error')}). "
                "Sorts will be queued and uploaded later."
            )

        return False, f"Unexpected server answer: HTTP {status}"

    def start(self):

        if self._thread is not None and self._thread.is_alive():
            return

        self._stop.clear()

        self._thread = threading.Thread(
            target=self._run,
            name="trashin-uploader",
            daemon=True,
        )

        self._thread.start()

    def close(self, timeout=5.0):
        """Stop the background thread. Queued events stay on disk."""

        self._stop.set()
        self._wake.set()

        if self._thread is not None:
            self._thread.join(timeout)

    def flush(self, timeout=10.0):
        """Block until the queue is empty or the timeout passes (for tests)."""

        deadline = time.monotonic() + timeout

        while time.monotonic() < deadline:

            if self.pending() == 0:
                return True

            self._wake.set()
            time.sleep(0.05)

        return self.pending() == 0

    # -------------------------------------------------
    # BACKGROUND WORKER
    # -------------------------------------------------

    def _run(self):

        backoff = self.initial_backoff

        while not self._stop.is_set():

            try:
                outcome = self._drain_once()
            except Exception as error:  # never let the thread die
                _log(f"Unexpected uploader error: {error!r}")
                outcome = "retry"

            if outcome == "sent":
                backoff = self.initial_backoff
                continue

            if outcome == "empty":
                backoff = self.initial_backoff
                self._wake.wait(self.idle_poll)
                self._wake.clear()
                continue

            # "retry" (server/network trouble) or "auth" (credentials)
            wait = self.max_backoff if outcome == "auth" else backoff
            backoff = min(backoff * 2, self.max_backoff)
            self._stop.wait(wait)

    def _queued_files(self):
        return sorted(self.outbox_dir.glob("*.json"))

    def _drain_once(self):
        """Try to deliver the OLDEST event. Returns sent|empty|retry|auth."""

        files = self._queued_files()

        if not files:
            return "empty"

        if not self.configured:
            self._report_problem(
                "Not configured (TRASHIN_API_URL / TRASHIN_KIOSK_KEY). "
                f"{len(files)} event(s) are waiting in outbox/."
            )
            return "auth"

        path = files[0]

        try:
            with open(path, "r", encoding="utf-8") as file:
                event = json.load(file)
            if not isinstance(event, dict):
                raise ValueError("event file is not a JSON object")
        except (OSError, ValueError) as error:
            _log(f"Unreadable event file {path.name}: {error}")
            self._reject(path)
            return "sent"

        status, body = self._request("POST", EVENTS_PATH, event)

        if status in SUCCESS_STATUSES:
            path.unlink(missing_ok=True)
            self._last_problem = None
            _log(
                f"Uploaded {event.get('event_id')} "
                f"({body.get('status', 'ok')}), "
                f"{self.pending()} still queued."
            )
            return "sent"

        if status in REJECT_STATUSES:
            _log(
                f"Server refused {event.get('event_id')} "
                f"(HTTP {status}: {body.get('error')} "
                f"{body.get('detail', '')}). Moved to outbox/rejected/."
            )
            self._reject(path)
            return "sent"

        if status in AUTH_STATUSES:
            self._report_problem(
                f"Server does not accept this kiosk "
                f"(HTTP {status}: {body.get('error')}). "
                f"{self.pending()} event(s) kept; will retry."
            )
            return "auth"

        if status is None:
            self._report_problem(
                f"Server unreachable ({body.get('error')}). "
                f"{self.pending()} event(s) kept; will retry."
            )
        else:
            self._report_problem(
                f"Server answered HTTP {status}. "
                f"{self.pending()} event(s) kept; will retry."
            )

        return "retry"

    # -------------------------------------------------
    # HELPERS
    # -------------------------------------------------

    def _reject(self, path):

        try:
            os.replace(path, self.rejected_dir / path.name)
        except OSError as error:
            _log(f"Could not move {path.name} to rejected/: {error}")

    def _report_problem(self, message):
        """Print a problem once, not every retry."""

        if message != self._last_problem:
            _log(message)
            self._last_problem = message

    def _is_local_url(self):

        host = self.api_url.split("://", 1)[-1].split("/", 1)[0]
        host = host.rsplit("@", 1)[-1].split(":", 1)[0]

        return (
            host in ("localhost", "127.0.0.1", "::1")
            or host.startswith("192.168.")
            or host.startswith("10.")
        )

    def _request(self, method, path, payload=None):
        """Returns (http_status or None, parsed_json_dict)."""

        data = None
        headers = {
            "X-Kiosk-Code": self.kiosk_code,
            "X-Kiosk-Key": self.kiosk_key,
            "Accept": "application/json",
            # Some shared hosts block urllib's default user agent.
            "User-Agent": "TRASH-In-Kiosk/1.0",
        }

        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"

        request = urllib.request.Request(
            self.api_url + path,
            data=data,
            headers=headers,
            method=method,
        )

        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return response.status, self._parse(response.read())

        except urllib.error.HTTPError as error:
            return error.code, self._parse(error.read())

        except (urllib.error.URLError, OSError, ValueError) as error:
            reason = getattr(error, "reason", error)
            return None, {"error": str(reason)}

    @staticmethod
    def _parse(raw):

        try:
            body = json.loads(raw.decode("utf-8"))
            return body if isinstance(body, dict) else {}
        except (ValueError, UnicodeDecodeError, AttributeError):
            return {}
