import time
import cv2
import numpy as np

from pathlib import Path
from datetime import datetime
from picamera2 import Picamera2


# ==========================================
# TRASH-In AUTOMATIC TRAY OBJECT DETECTOR
# ==========================================

BASE_DIR = Path(__file__).resolve().parent

CAPTURE_DIR = BASE_DIR / "captured_images"
CAPTURE_DIR.mkdir(parents=True, exist_ok=True)

CAMERA_SIZE = (1280, 720)

# Focus detection on the tray and the area
# where waste is placed.
ROI = (0, 40, 1180, 680)

# Detection sensitivity
PIXEL_THRESHOLD = 30
MIN_OBJECT_AREA = 2500

# Confirmation
PRESENT_CONFIRM_FRAMES = 6
EMPTY_CONFIRM_FRAMES = 10

FRAME_DELAY = 0.06

# Fast background calibration
BACKGROUND_SAMPLES = 5
BACKGROUND_DELAY = 0.08

# Reduce minor texture and positional differences.
BLUR_SIZE = 21

# After a successful sort the tray has already been dumped, so
# do not wait forever for "removal". If the camera still sees a
# difference after this many seconds, re-learn the empty tray.
POST_SORT_CLEAR_TIMEOUT = 8


class TrayObjectDetector:

    def __init__(self):

        self.camera = None
        self.background = None

        self.object_present = False
        self.last_largest_area = 0

        self.calibration_count = 0

        try:

            self.camera = Picamera2()

            config = self.camera.create_video_configuration(
                main={
                    "size": CAMERA_SIZE,
                    "format": "RGB888"
                }
            )

            self.camera.configure(config)
            self.camera.start()

            time.sleep(2)

            print("TRASH-In automatic camera initialized.")
            print("Resolution: 1280 x 720")
            print("Tray ROI:", ROI)

        except Exception:

            self.close()
            raise

    # ======================================
    # CAPTURE FRAME
    # ======================================

    def capture_frame(self):

        if self.camera is None:

            raise RuntimeError(
                "Camera is unavailable."
            )

        frame = self.camera.capture_array()

        return cv2.cvtColor(
            frame,
            cv2.COLOR_RGB2GRAY
        )

    # ======================================
    # PREPARE FRAME
    # ======================================

    def prepare_frame(self, frame):

        x, y, width, height = ROI

        frame = frame[
            y:y + height,
            x:x + width
        ]

        if frame.size == 0:

            raise RuntimeError(
                "Invalid camera detection region."
            )

        return cv2.GaussianBlur(
            frame,
            (BLUR_SIZE, BLUR_SIZE),
            0
        )

    # ======================================
    # CAPTURE EMPTY-TRAY BACKGROUND
    # ======================================

    def initialize_background(self):

        if self.camera is None:

            raise RuntimeError(
                "Camera is unavailable."
            )

        print("\n" + "=" * 45)
        print("EMPTY-TRAY CALIBRATION")
        print("=" * 45)

        print(
            f"Capturing {BACKGROUND_SAMPLES} "
            "empty-tray images."
        )

        print(
            "Keep the tray completely empty "
            "and stationary."
        )

        samples = []

        for index in range(BACKGROUND_SAMPLES):

            frame = self.prepare_frame(
                self.capture_frame()
            )

            samples.append(frame)

            print(
                f"Background image "
                f"{index + 1}/{BACKGROUND_SAMPLES}"
            )

            time.sleep(BACKGROUND_DELAY)

        self.background = np.median(
            np.stack(samples),
            axis=0
        ).astype(np.uint8)

        self.calibration_count += 1

        self.last_largest_area = 0
        self.object_present = False

        print("Empty-tray background established.")
        print(
            "Calibration cycle:",
            self.calibration_count
        )

        print("Object monitoring enabled.")

        return True

    # ======================================
    # CAPTURE WASTE IMAGE
    # ======================================

    def capture_image(self):

        if self.camera is None:

            raise RuntimeError(
                "Camera is unavailable."
            )

        frame = self.camera.capture_array()

        timestamp = datetime.now().strftime(
            "%Y%m%d_%H%M%S_%f"
        )

        image_path = (
            CAPTURE_DIR /
            f"waste_{timestamp}.jpg"
        )

        # Picamera2 returns RGB888.
        # OpenCV imwrite expects BGR.
        bgr_frame = cv2.cvtColor(
            frame,
            cv2.COLOR_RGB2BGR
        )

        success = cv2.imwrite(
            str(image_path),
            bgr_frame
        )

        if not success:

            raise RuntimeError(
                "Failed to save waste image."
            )

        print(
            "Waste image captured:",
            image_path.name
        )

        return image_path

    # ======================================
    # DETECT OBJECT
    # ======================================

    def detect_object(self):

        if self.background is None:

            raise RuntimeError(
                "Empty-tray background is not initialized."
            )

        frame = self.prepare_frame(
            self.capture_frame()
        )

        # Compensate for global brightness drift (camera
        # auto-exposure / room lighting) so it is not mistaken
        # for an object.
        brightness_shift = (
            float(self.background.mean())
            - float(frame.mean())
        )

        frame = np.clip(
            frame.astype(np.float32) + brightness_shift,
            0,
            255
        ).astype(np.uint8)

        difference = cv2.absdiff(
            self.background,
            frame
        )

        _, threshold = cv2.threshold(
            difference,
            PIXEL_THRESHOLD,
            255,
            cv2.THRESH_BINARY
        )

        kernel = np.ones(
            (5, 5),
            np.uint8
        )

        threshold = cv2.morphologyEx(
            threshold,
            cv2.MORPH_OPEN,
            kernel
        )

        threshold = cv2.morphologyEx(
            threshold,
            cv2.MORPH_CLOSE,
            kernel
        )

        contours, _ = cv2.findContours(
            threshold,
            cv2.RETR_EXTERNAL,
            cv2.CHAIN_APPROX_SIMPLE
        )

        self.last_largest_area = max(
            (
                cv2.contourArea(contour)
                for contour in contours
            ),
            default=0
        )

        return (
            self.last_largest_area
            >= MIN_OBJECT_AREA
        )

    # ======================================
    # WAIT FOR NEW WASTE
    # ======================================

    def wait_for_item(self):

        # First cycle or recovery.
        if self.background is None:

            self.initialize_background()

        consecutive_frames = 0
        checked_frames = 0

        print("\n" + "=" * 45)
        print("TRASH-In IS READY")
        print("=" * 45)

        print("Waiting for new waste...")

        while True:

            detected = self.detect_object()

            checked_frames += 1

            if detected:

                consecutive_frames += 1

            else:

                consecutive_frames = 0

            if checked_frames % 30 == 0:

                print(
                    f"Monitoring | "
                    f"Area: {self.last_largest_area:.0f} | "
                    f"Confirmation: "
                    f"{consecutive_frames}/"
                    f"{PRESENT_CONFIRM_FRAMES}"
                )

            if (
                consecutive_frames
                >= PRESENT_CONFIRM_FRAMES
            ):

                self.object_present = True

                print("\nWASTE DETECTED!")

                print(
                    "Object area:",
                    round(self.last_largest_area)
                )

                print("Object presence confirmed.")

                return True

            time.sleep(FRAME_DELAY)

    # ======================================
    # WAIT FOR WASTE REMOVAL
    # ======================================

    def wait_until_removed(self, timeout=None):

        # timeout=None: wait indefinitely (user must remove item).
        # timeout=N: after N seconds, assume the tray is empty
        # (item was dumped by the sorter) and recalibrate.
        started = time.monotonic()
        consecutive_empty = 0
        checked_frames = 0

        print("\nWaiting for waste removal...")
        print("Remove the previous item from the tray.")

        while True:

            detected = self.detect_object()

            checked_frames += 1

            if detected:

                consecutive_empty = 0

            else:

                consecutive_empty += 1

            if checked_frames % 10 == 0:

                print(
                    f"Removal check | "
                    f"Area: {self.last_largest_area:.0f} | "
                    f"Detected: {detected} | "
                    f"Empty: "
                    f"{consecutive_empty}/"
                    f"{EMPTY_CONFIRM_FRAMES}"
                )

            if (
                consecutive_empty
                >= EMPTY_CONFIRM_FRAMES
            ):

                self.object_present = False

                print("\nTRAY CLEARED.")

                # IMPORTANT:
                # Capture a NEW empty background
                # after every completed cycle.

                print(
                    "\nPreparing next detection cycle..."
                )

                self.initialize_background()

                print("\nNEXT CYCLE READY.")

                return True

            if (
                timeout is not None
                and time.monotonic() - started >= timeout
            ):
                print(
                    "\nTray still differs from background "
                    f"after {timeout}s; recalibrating."
                )

                self.initialize_background()

                print("\nNEXT CYCLE READY.")

                return True

            time.sleep(FRAME_DELAY)

    # ======================================
    # RELEASE CAMERA
    # ======================================

    def close(self):

        if self.camera is not None:

            try:

                self.camera.stop()

            except Exception:

                pass

            try:

                self.camera.close()

            finally:

                self.camera = None

        self.background = None

        print("Object detector camera released.")


# ==========================================
# INDEPENDENT DETECTOR TEST
# ==========================================

if __name__ == "__main__":

    detector = TrayObjectDetector()

    try:

        detector.initialize_background()

        while True:

            detector.wait_for_item()

            detector.capture_image()

            detector.wait_until_removed()

    except KeyboardInterrupt:

        print("\nDetector test stopped.")

    except Exception as error:

        print("\nDETECTOR ERROR:", repr(error))

    finally:

        detector.close()
