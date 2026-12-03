"""Runs the REAL main.py controller with fake hardware and a fake web server.

Proves: classify -> sort -> weigh -> queue -> upload, and that a failed
upload never stops sorting. No Raspberry Pi hardware needed.

    python test_upload_flow.py
"""

import sys
import tempfile
import types
import unittest

from pathlib import Path

from test_sync_client import FakeServer


# ---- fake hardware modules (must exist before `import main`) ----------

class FakeDetector:

    def __init__(self):
        self.items = []          # classifier results to hand out, in order
        self.camera = object()

    def capture_image(self):
        return "fake.jpg"

    def initialize_background(self):
        return True

    def wait_for_item(self):
        if not self.items:
            raise KeyboardInterrupt
        return True

    def wait_until_removed(self, timeout=None):
        return True

    def close(self):
        pass


class FakeSorter:

    faulted = False

    def __init__(self):
        self.sorted = []

    def home(self):
        pass

    def sort(self, category):
        self.sorted.append(category)

    def close(self):
        pass


class FakeWeighing:

    def __init__(self, weight=0.35, fail=False):
        self.weight = weight
        self.fail = fail

    def tare(self, category):
        if self.fail:
            raise RuntimeError("HX711 not responding")

    def get_stable_weight(self, category):
        return self.weight

    def close(self):
        pass


_results = []


def _fake_classify(path):
    return _results.pop(0)


for name, attrs in {
    "object_detector": {"TrayObjectDetector": FakeDetector},
    "servo_module": {"WasteSorter": FakeSorter},
    "weighing_module": {"WasteWeighing": FakeWeighing},
}.items():
    module = types.ModuleType(name)
    module.__dict__.update(attrs)
    sys.modules[name] = module

ai_pkg = types.ModuleType("ai")
ai_pkg.__path__ = []
ai_classifier = types.ModuleType("ai.classifier")
ai_classifier.classify_image = _fake_classify
sys.modules["ai"] = ai_pkg
sys.modules["ai.classifier"] = ai_classifier

import main  # noqa: E402  (the real controller)
from sync_client import EventUploader  # noqa: E402

main.update_state = lambda *a, **k: None   # don't write kiosk_state.json


def result(category, confidence=0.95):
    return {"predicted_class": category, "confidence": confidence, "decision": "accept"}


class FlowTests(unittest.TestCase):

    def setUp(self):
        _results.clear()
        self.server = FakeServer()
        self.tmp = tempfile.TemporaryDirectory()
        self.uploader = EventUploader(
            self.server.url, "TRASH-IN-001", "tk_secret",
            outbox_dir=Path(self.tmp.name) / "outbox",
            timeout=2, initial_backoff=0.05, max_backoff=0.2, idle_poll=0.2,
        )
        self.sorter = FakeSorter()
        self.detector = FakeDetector()
        main.COMPLETION_DISPLAY_SECONDS = 0

    def tearDown(self):
        self.uploader.close()
        self.server.stop()
        self.tmp.cleanup()

    def controller(self, weighing=None):
        return main.WasteController(
            self.detector, self.sorter, weighing,
            main.RemoteRecorder(self.uploader, "TRASH-IN-001"),
        )

    def run_one(self, category, weighing=None, confidence=0.95):
        # Low confidence makes the controller recapture up to
        # MAX_CAPTURE_ATTEMPTS times, so the camera must answer each time.
        attempts = 1 if confidence >= main.CONFIDENCE_THRESHOLD else main.MAX_CAPTURE_ATTEMPTS
        for _ in range(attempts):
            _results.append(result(category, confidence))
        self.controller(weighing).process_waste()

    def test_plastic_bottle_with_weight(self):
        self.run_one("Plastic Bottle", FakeWeighing(0.35))
        self.assertTrue(self.uploader.flush(5))
        e = self.server.received[0]
        self.assertEqual(e["category_key"], "plastic_bottle")
        self.assertEqual(e["weight_before"], 0.0)
        self.assertEqual(e["weight_after"], 0.35)
        self.assertEqual(e["measurement_status"], "provisional")
        self.assertEqual(e["kiosk_code"], "TRASH-IN-001")
        self.assertTrue(e["completed_at"].endswith("+00:00"))
        self.assertEqual(self.sorter.sorted, ["Plastic Bottle"])

    def test_tin_can_weight(self):
        self.run_one("Tin Can", FakeWeighing(0.08))
        self.assertTrue(self.uploader.flush(5))
        e = self.server.received[0]
        self.assertEqual((e["category_key"], e["weight_after"]), ("tin_can", 0.08))

    def test_glass_bottle_counts_one_piece(self):
        self.run_one("Glass Bottle")
        self.assertTrue(self.uploader.flush(5))
        e = self.server.received[0]
        self.assertEqual((e["category_key"], e["bottle_count"]), ("glass_bottle", 1))
        self.assertEqual(e["measurement_status"], "verified")

    def test_residual_and_biodegradable(self):
        self.run_one("Residual Waste")
        self.run_one("Biodegradable Waste")
        self.assertTrue(self.uploader.flush(5))
        self.assertEqual([e["category_key"] for e in self.server.received],
                         ["residual", "biodegradable"])

    def test_weighing_failure_still_sorts_and_uploads_unavailable(self):
        self.run_one("Plastic Bottle", FakeWeighing(fail=True))
        self.assertTrue(self.uploader.flush(5))
        e = self.server.received[0]
        self.assertEqual(e["measurement_status"], "unavailable")
        self.assertIsNone(e["weight_after"])
        self.assertEqual(self.sorter.sorted, ["Plastic Bottle"])

    def test_no_load_cell_module_still_works(self):
        self.run_one("Tin Can", weighing=None)
        self.assertTrue(self.uploader.flush(5))
        self.assertEqual(self.server.received[0]["measurement_status"], "unavailable")

    def test_unsupported_and_uncertain_are_not_sorted_or_uploaded(self):
        self.run_one("Unsupported")
        self.run_one("Plastic Bottle", FakeWeighing(), confidence=0.40)
        self.assertEqual(self.sorter.sorted, [])
        self.assertEqual(self.uploader.pending(), 0)
        self.assertEqual(self.server.received, [])

    def test_server_down_does_not_stop_sorting_and_nothing_is_lost(self):
        self.server.mode = "500"
        self.run_one("Glass Bottle")
        self.run_one("Residual Waste")
        self.assertEqual(self.sorter.sorted, ["Glass Bottle", "Residual Waste"])
        self.assertEqual(self.uploader.pending(), 2)
        self.server.mode = "ok"
        self.assertTrue(self.uploader.flush(8))
        self.assertEqual(len(self.server.received), 2)

    def test_wrong_kiosk_key_keeps_sorting_but_server_saves_nothing(self):
        self.server.mode = "401"
        self.run_one("Glass Bottle")
        self.assertEqual(self.sorter.sorted, ["Glass Bottle"])
        self.assertFalse(self.uploader.flush(0.6))
        self.assertEqual(self.uploader.pending(), 1)

    def test_main_full_startup_and_shutdown(self):
        """main.main(): ping, run one item, Ctrl+C, clean shutdown."""
        _results.append(result("Glass Bottle"))
        calls = {"n": 0}

        class OneItemDetector(FakeDetector):
            def wait_for_item(inner):
                calls["n"] += 1
                if calls["n"] > 1:
                    raise KeyboardInterrupt
                return True

        main.TrayObjectDetector = OneItemDetector
        main.CONFIG = {"api_url": self.server.url, "kiosk_code": "TRASH-IN-001", "kiosk_key": "tk_secret"}

        created = []
        real = main.EventUploader

        def capture(**kwargs):
            kwargs["outbox_dir"] = Path(self.tmp.name) / "main_outbox"
            kwargs["initial_backoff"] = 0.05
            kwargs["idle_poll"] = 0.2
            u = real(**kwargs)
            created.append(u)
            return u

        main.EventUploader = capture
        try:
            main.COMPLETION_DISPLAY_SECONDS = 0
            main.main()
        finally:
            main.EventUploader = real

        self.assertEqual(len(created), 1)
        self.assertTrue(created[0].flush(5))
        self.assertEqual(self.server.received[0]["category_key"], "glass_bottle")
        self.assertFalse(created[0]._thread.is_alive())


if __name__ == "__main__":
    unittest.main(verbosity=2)
