import time
import uuid
import traceback

from datetime import datetime, timezone

from object_detector import TrayObjectDetector
from ai.classifier import classify_image
from servo_module import WasteSorter
from weighing_module import WasteWeighing

from kiosk_state import update_state

from config import load_config
from sync_client import EventUploader


# =====================================================
# TRASH-In SYSTEM CONFIGURATION
# =====================================================

CONFIG = load_config()

# Set in .env (TRASHIN_KIOSK_CODE / TRASHIN_KIOSK_KEY / TRASHIN_API_URL).
KIOSK_CODE = CONFIG["kiosk_code"]

CONFIDENCE_THRESHOLD = 0.80
MAX_CAPTURE_ATTEMPTS = 3

COMPLETION_DISPLAY_SECONDS = 2
POST_SORT_CLEAR_TIMEOUT = 8

CATEGORY_KEYS = {
    "Plastic Bottle": "plastic_bottle",
    "Glass Bottle": "glass_bottle",
    "Tin Can": "tin_can",
    "Residual Waste": "residual",
    "Biodegradable Waste": "biodegradable",
}

WEIGHT_CATEGORIES = {
    "Plastic Bottle",
    "Tin Can"
}

ACCEPTED_CATEGORIES = set(CATEGORY_KEYS)


# =====================================================
# REMOTE EVENT RECORDER
# =====================================================
#
# The kiosk no longer has a database. Each finished sort is
# queued on disk and uploaded to the web system by sync_client.
# The server checks the Kiosk ID + key and calculates the peso
# value from the owner's current rates.

class RemoteRecorder:

    def __init__(self, uploader, kiosk_code):

        self.uploader = uploader
        self.kiosk_code = kiosk_code

        print("Remote recorder initialized.")
        print("Kiosk:", kiosk_code)

    def record(
        self,
        event_id,
        category,
        confidence,
        before_weight=None,
        after_weight=None,
        bottle_count=None,
        measurement_status=None
    ):

        if category in WEIGHT_CATEGORIES:

            measurement_status = (
                measurement_status or "unavailable"
            )

        else:

            measurement_status = "verified"

        event = {

            "event_id": event_id,

            "kiosk_code": self.kiosk_code,

            "category_key": CATEGORY_KEYS[category],

            "weight_before": before_weight,

            "weight_after": after_weight,

            "bottle_count": bottle_count,

            "measurement_status": measurement_status,

            "confidence": round(float(confidence), 4),

            "completed_at": datetime.now(
                timezone.utc
            ).isoformat()
        }

        self.uploader.enqueue(event)

        print("\n===== EVENT QUEUED FOR UPLOAD =====")

        print("Event ID:", event_id)
        print("Category:", category)
        print("Measurement Status:", measurement_status)

        print(
            "Waiting in upload queue:",
            self.uploader.pending()
        )

        return event


# =====================================================
# CENTRAL WASTE PROCESSING CONTROLLER
# =====================================================

class WasteController:

    def __init__(
        self,
        detector,
        sorter,
        weighing,
        recorder
    ):

        self.detector = detector
        self.sorter = sorter
        self.weighing = weighing
        self.recorder = recorder

        self.busy = False

        print(
            "TRASH-In integrated controller initialized."
        )

    # =================================================
    # CLASSIFICATION AND AUTOMATIC RECAPTURE
    # =================================================

    def classify_waste(self):

        last_result = None

        for attempt in range(
            1,
            MAX_CAPTURE_ATTEMPTS + 1
        ):

            update_state(
                "classifying" if attempt == 1
                else "retrying"
            )

            if attempt > 1:
                time.sleep(0.4)

            print(
                f"\nClassification attempt "
                f"{attempt}/{MAX_CAPTURE_ATTEMPTS}"
            )

            image_path = self.detector.capture_image()

            result = classify_image(image_path)

            if not isinstance(result, dict):

                print(
                    "Classifier returned an invalid result."
                )

                continue

            last_result = result

            category = result.get("predicted_class")

            confidence = float(
                result.get("confidence", 0.0)
            )

            print("\nCLASSIFICATION RESULT")
            print("Category:", category)

            print(
                f"Confidence: {confidence * 100:.2f}%"
            )

            print(
                "AI decision:",
                result.get("decision", "Not provided")
            )

            if category == "Unsupported":
                return result

            if (
                category in ACCEPTED_CATEGORIES
                and confidence >= CONFIDENCE_THRESHOLD
            ):

                return result

            print(
                "Low confidence or invalid category; "
                "retrying capture."
            )

        return last_result

    # =================================================
    # SAFE TRAY REMOVAL
    # =================================================

    def _wait_for_removal_safely(self, after_sort=False):

        while True:

            try:

                if not after_sort:
                    update_state("awaiting_removal")

                # After a completed sort the item is already in
                # a bin: never wait forever, recalibrate instead.
                self.detector.wait_until_removed(
                    timeout=(
                        POST_SORT_CLEAR_TIMEOUT
                        if after_sort else None
                    )
                )

                print(
                    "Tray clearance confirmed."
                )

                return True

            except KeyboardInterrupt:

                raise

            except Exception as error:

                print(
                    "\nTRAY CLEARANCE ERROR:",
                    repr(error)
                )

                update_state("fault")

                print(
                    "The next item will not be processed "
                    "until tray clearance is confirmed."
                )

                time.sleep(1)

    # =================================================
    # PROCESS ONE WASTE ITEM
    # =================================================

    def process_waste(self):

        if self.busy:

            print(
                "Processing request ignored: "
                "controller is busy."
            )

            return

        self.busy = True

        event_id = str(uuid.uuid4())

        sorted_successfully = False

        try:

            update_state("detecting")

            print("\n" + "=" * 50)
            print("TRASH-In WASTE PROCESSING")
            print("=" * 50)

            # -----------------------------------------
            # 1. CLASSIFY WASTE
            # -----------------------------------------

            result = self.classify_waste()

            if result is None:

                update_state("uncertain")

                print(
                    "No valid classification result."
                )

                print(
                    "Please remove the item."
                )

                self._wait_for_removal_safely()

                return

            category = result.get("predicted_class")

            confidence = float(
                result.get("confidence", 0.0)
            )

            # -----------------------------------------
            # 2. REJECT UNSUPPORTED WASTE
            # -----------------------------------------

            if category == "Unsupported":

                update_state("unsupported")

                print("\nWASTE NOT ACCEPTED.")

                print(
                    "Please remove the waste item."
                )

                self._wait_for_removal_safely()

                return

            # -----------------------------------------
            # 3. REJECT LOW-CONFIDENCE RESULTS
            # -----------------------------------------

            if (
                category not in ACCEPTED_CATEGORIES
                or confidence < CONFIDENCE_THRESHOLD
            ):

                update_state("uncertain")

                print(
                    "\nCLASSIFICATION UNCERTAIN."
                )

                print(
                    "Please remove the item and try again."
                )

                self._wait_for_removal_safely()

                return

            # -----------------------------------------
            # 4. ACCEPT CLASSIFICATION
            # -----------------------------------------

            update_state("identified", category)

            print(
                "\nWASTE IDENTIFIED:",
                category
            )

            before_weight = None
            after_weight = None
            bottle_count = None

            measurement_status = "verified"

            # -----------------------------------------
            # 5. PRE-SORTING WEIGHT BASELINE
            # -----------------------------------------

            if category in WEIGHT_CATEGORIES:

                measurement_status = "unavailable"

                print(
                    f"\nPreparing {category} "
                    "bin measurement..."
                )

                if self.weighing is not None:

                    try:

                        self.weighing.tare(category)

                        before_weight = 0.0

                        print(
                            "New-deposit baseline established."
                        )

                    except Exception as weight_error:

                        before_weight = None

                        print(
                            "\nWARNING: Load-cell tare failed."
                        )

                        print(
                            "Sorting will continue without "
                            "a verified weight."
                        )

                        print(
                            "Tare diagnostic:",
                            repr(weight_error)
                        )

                else:

                    print(
                        "Load-cell module unavailable. "
                        "Sorting will continue."
                    )

            # -----------------------------------------
            # 6. PHYSICAL SORTING
            # -----------------------------------------

            update_state("sorting", category)

            print(
                "\nActivating sorting mechanism..."
            )

            self.sorter.sort(category)

            sorted_successfully = True

            print(
                "Sorting sequence completed."
            )

            # -----------------------------------------
            # 7. POST-SORTING WEIGHT MEASUREMENT
            # -----------------------------------------

            if category in WEIGHT_CATEGORIES:

                if (
                    self.weighing is not None
                    and before_weight is not None
                ):

                    print(
                        "\nMeasuring deposited waste..."
                    )

                    try:

                        candidate_weight = float(
                            self.weighing.get_stable_weight(
                                category
                            )
                        )

                        if not (
                            0 < candidate_weight < 3
                        ):

                            raise ValueError(
                                "Implausible deposited weight: "
                                f"{candidate_weight:.4f} kg"
                            )

                        after_weight = candidate_weight

                        measurement_status = "provisional"

                        print(
                            "Provisional deposited weight:",
                            f"{after_weight:.3f} kg"
                        )

                    except Exception as weight_error:

                        before_weight = None
                        after_weight = None

                        measurement_status = "unavailable"

                        print(
                            "\nWARNING: Weight measurement failed."
                        )

                        print(
                            "The item was already sorted."
                        )

                        print(
                            "Recording will continue without "
                            "weight or estimated value."
                        )

                        print(
                            "Weight diagnostic:",
                            repr(weight_error)
                        )

                else:

                    measurement_status = "unavailable"

                    print(
                        "Weight unavailable. "
                        "Recording without weight or valuation."
                    )

            # -----------------------------------------
            # 8. GLASS BOTTLE COUNT
            # -----------------------------------------

            elif category == "Glass Bottle":

                bottle_count = 1

                print(
                    "Glass bottle software count: 1 piece"
                )

            # -----------------------------------------
            # 9. QUEUE EVENT FOR UPLOAD
            # -----------------------------------------

            update_state("recording", category)

            print(
                "\nQueueing event for upload..."
            )

            queued_event = self.recorder.record(

                event_id=event_id,

                category=category,

                confidence=confidence,

                before_weight=before_weight,

                after_weight=after_weight,

                bottle_count=bottle_count,

                measurement_status=measurement_status
            )

            # -----------------------------------------
            # 10. COMPLETION FEEDBACK
            # -----------------------------------------

            update_state("completed", category)

            print("\n" + "=" * 50)
            print("WASTE PROCESSING COMPLETED")
            print("=" * 50)

            print("Event ID:", event_id)

            print("Category:", category)

            print("Upload queue: SUCCESS")

            if measurement_status == "unavailable":

                print(
                    "Weight status: UNAVAILABLE"
                )

                print(
                    "Estimated monetary value: NOT CALCULATED"
                )

            elif measurement_status == "provisional":

                print(
                    "Weight status: PROVISIONAL"
                )

            time.sleep(COMPLETION_DISPLAY_SECONDS)

            # -----------------------------------------
            # 11. CONFIRM TRAY IS CLEAR (item already sorted)
            # -----------------------------------------

            self._wait_for_removal_safely(after_sort=True)

        except KeyboardInterrupt:

            raise

        except Exception as error:

            update_state("fault")

            print("\n" + "!" * 50)
            print("TRASH-In PROCESSING ERROR")
            print("!" * 50)

            print("Event ID:", event_id)

            print(
                "Sorting completed before error:",
                sorted_successfully
            )

            print("Error:", repr(error))

            traceback.print_exc()

            print(
                "The system will not mark an unsuccessful "
                "sorting or recording operation as completed."
            )

            raise

        finally:

            self.busy = False

    # =================================================
    # CONTINUOUS AUTOMATIC OPERATION
    # =================================================

    def run(self):

        update_state("starting")

        print("\n" + "=" * 50)
        print("TRASH-In AUTOMATIC INTEGRATED SYSTEM")
        print("=" * 50)

        print("AI confidence threshold: 80%")
        print("Object detection: OpenCV")
        print("Camera: Raspberry Pi Camera")
        print("Servo sorting: ENABLED")
        print("Weight status: PROVISIONAL")
        print("Load-cell failure: NON-BLOCKING")
        print("Upload to web system: ENABLED")
        print("IR sensor: NOT REQUIRED")

        # ---------------------------------------------
        # 1. HOME THE SORTING MECHANISM
        # ---------------------------------------------

        print("\nHoming sorting mechanism...")

        self.sorter.home()

        print("Servo homing completed.")

        time.sleep(1)

        # ---------------------------------------------
        # 2. INITIAL BACKGROUND CALIBRATION
        # ---------------------------------------------

        if not self.detector.initialize_background():

            raise RuntimeError(
                "Initial empty-tray calibration failed."
            )

        # ---------------------------------------------
        # 3. CONTINUOUS MONITORING
        # ---------------------------------------------

        print("\n" + "=" * 50)
        print("TRASH-In IS NOW READY")
        print("=" * 50)

        while True:

            try:

                update_state("ready")

                self.detector.wait_for_item()

                self.process_waste()

            except KeyboardInterrupt:

                raise

            except Exception as error:

                update_state("fault")

                print("\n" + "=" * 50)
                print("RECOVERABLE CYCLE ERROR")
                print("=" * 50)

                print("Error:", repr(error))

                traceback.print_exc()

                # -------------------------------------
                # SERVO FAULT: STOP SAFELY
                # -------------------------------------

                if getattr(
                    self.sorter,
                    "faulted",
                    False
                ):

                    print(
                        "SERVO FAULT DETECTED."
                    )

                    print(
                        "Inspect the sorting mechanism "
                        "before restarting."
                    )

                    break

                # -------------------------------------
                # CAMERA FAULT: STOP SAFELY
                # -------------------------------------

                if getattr(
                    self.detector,
                    "camera",
                    None
                ) is None:

                    print(
                        "CAMERA UNAVAILABLE."
                    )

                    print(
                        "Restart required after inspection."
                    )

                    break

                # -------------------------------------
                # RECOVERY: CONFIRM TRAY CLEARANCE
                # -------------------------------------

                print(
                    "\nChecking tray before recovery..."
                )

                try:

                    self._wait_for_removal_safely()

                except KeyboardInterrupt:

                    raise

                print(
                    "\nTray clearance confirmed."
                )

                print(
                    "Returning to automatic monitoring."
                )


# =====================================================
# HARDWARE INITIALIZATION AND SHUTDOWN
# =====================================================

def main():

    detector = None
    sorter = None
    weighing = None
    uploader = None

    try:

        print("\nINITIALIZING TRASH-In")

        # ---------------------------------------------
        # 1. WEB SYSTEM UPLOADER
        # ---------------------------------------------
        # Never blocks sorting: if the server is unreachable or
        # rejects this kiosk, sorts are kept on disk and uploaded
        # as soon as the server accepts them.

        uploader = EventUploader(
            api_url=CONFIG["api_url"],
            kiosk_code=KIOSK_CODE,
            kiosk_key=CONFIG["kiosk_key"]
        )

        accepted, message = uploader.ping()

        print(
            ("Web system: " if accepted else "WARNING: ")
            + message
        )

        if uploader.pending():

            print(
                f"{uploader.pending()} earlier sort(s) are "
                "waiting to be uploaded."
            )

        recorder = RemoteRecorder(uploader, KIOSK_CODE)

        # ---------------------------------------------
        # 2. SERVO CONTROLLER
        # ---------------------------------------------

        sorter = WasteSorter()

        # ---------------------------------------------
        # 3. LOAD CELLS
        # ---------------------------------------------

        try:

            weighing = WasteWeighing()

        except Exception as weighing_error:

            weighing = None

            print(
                "\nWARNING: Load-cell module unavailable."
            )

            print(
                "The kiosk will continue without "
                "weight measurements."
            )

            print(
                "Diagnostic:",
                repr(weighing_error)
            )

        # ---------------------------------------------
        # 4. CAMERA AND OBJECT DETECTOR
        # ---------------------------------------------

        detector = TrayObjectDetector()

        # ---------------------------------------------
        # 5. CENTRAL CONTROLLER
        # ---------------------------------------------

        controller = WasteController(

            detector=detector,

            sorter=sorter,

            weighing=weighing,

            recorder=recorder
        )

        # ---------------------------------------------
        # 6. START AUTOMATIC OPERATION
        # ---------------------------------------------

        controller.run()

    except KeyboardInterrupt:

        print(
            "\nTRASH-In interrupted by operator."
        )

    except Exception as error:

        update_state("fault")

        print("\nSYSTEM ERROR:", repr(error))

        traceback.print_exc()

    finally:

        print("\nReleasing hardware resources...")

        if detector is not None:

            try:

                detector.close()

            except Exception as error:

                print(
                    "Camera shutdown error:",
                    repr(error)
                )

        if sorter is not None:

            try:

                sorter.close()

            except Exception as error:

                print(
                    "Servo shutdown error:",
                    repr(error)
                )

        if weighing is not None:

            try:

                weighing.close()

            except Exception as error:

                print(
                    "Weighing shutdown error:",
                    repr(error)
                )

        if uploader is not None:

            try:

                uploader.close()

            except Exception as error:

                print(
                    "Uploader shutdown error:",
                    repr(error)
                )

        update_state("fault")

        print(
            "\nTRASH-In shutdown complete."
        )


# =====================================================
# ENTRY POINT
# =====================================================

if __name__ == "__main__":

    main()
