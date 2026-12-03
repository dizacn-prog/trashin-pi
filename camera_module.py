
from pathlib import Path
from datetime import datetime
from picamera2 import Picamera2
import time


# ==========================================
# TRASH-In CAMERA MODULE
# ==========================================

BASE_DIR = Path(__file__).resolve().parent
CAPTURE_DIR = BASE_DIR / "captured_images"

CAPTURE_DIR.mkdir(parents=True, exist_ok=True)

IMAGE_WIDTH = 1280
IMAGE_HEIGHT = 720


class WasteCamera:

    def __init__(self):

        self.camera = Picamera2()

        try:
            configuration = (
                self.camera.create_still_configuration(
                    main={
                        "size": (
                            IMAGE_WIDTH,
                            IMAGE_HEIGHT
                        )
                    }
                )
            )

            self.camera.configure(configuration)
            self.camera.start()

            # Allow exposure and white balance to settle
            time.sleep(2)

        except Exception:
            self.camera.close()
            raise

        print("TRASH-In camera initialized.")
        print(
            f"Resolution: "
            f"{IMAGE_WIDTH} x {IMAGE_HEIGHT}"
        )

    def capture_image(self):

        timestamp = datetime.now().strftime(
            "%Y%m%d_%H%M%S_%f"
        )

        image_path = (
            CAPTURE_DIR / f"waste_{timestamp}.jpg"
        )

        self.camera.capture_file(str(image_path))

        print(f"Image captured: {image_path.name}")

        return image_path

    def close(self):

        try:
            self.camera.stop()
        finally:
            self.camera.close()

        print("Camera released successfully.")


# ==========================================
# INDEPENDENT CAMERA TEST
# ==========================================

if __name__ == "__main__":

    camera = WasteCamera()

    try:
        input(
            "\nPlace one waste item on the tray "
            "and press ENTER..."
        )

        image_path = camera.capture_image()

        print("\nCAMERA TEST SUCCESSFUL")
        print(f"Saved image: {image_path}")

    except KeyboardInterrupt:
        print("\nCamera test cancelled.")

    finally:
        camera.close()
