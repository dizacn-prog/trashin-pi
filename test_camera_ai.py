
from camera_module import WasteCamera
from ai.classifier import classify_image
import time


# ==========================================
# TRASH-In CAMERA AND AI INTEGRATION TEST
# ==========================================

camera = WasteCamera()

try:

    while True:

        print("\n" + "=" * 50)
        print("TRASH-In CAMERA AND AI TEST")
        print("=" * 50)

        command = input(
            "\nPlace one waste item on the tray.\n"
            "Press ENTER to classify or Q to quit: "
        ).strip().lower()

        if command == "q":
            break

        if command != "":
            continue

        print("\nCapturing waste image...")

        start = time.perf_counter()

        image_path = camera.capture_image()

        print("Analyzing waste...")

        result = classify_image(str(image_path))

        elapsed = (
            time.perf_counter() - start
        ) * 1000

        print("\n===== CLASSIFICATION RESULT =====")

        print(
            "Category:",
            result["predicted_class"]
        )

        print(
            f"Confidence: "
            f"{result['confidence'] * 100:.2f}%"
        )

        print("Decision:", result["decision"])

        print(
            f"Total processing time: "
            f"{elapsed:.2f} ms"
        )

        if result["decision"] == "UNSUPPORTED":

            print("\nWASTE NOT ACCEPTED")
            print("Please remove the waste item.")

        elif result["decision"] == "REVIEW":

            print("\nLOW CONFIDENCE")
            print("Classification requires recapture.")

        elif (
            result["decision"]
            == "ELIGIBLE_FOR_VALIDATION"
        ):

            print("\nWASTE IDENTIFIED")
            print("Eligible for automated sorting.")

        else:

            print("\nUNKNOWN DECISION")
            print("Sorting not permitted.")

        print(
            "\nRemove the current item "
            "before testing another."
        )

except KeyboardInterrupt:

    print("\nTest stopped by user.")

finally:

    camera.close()

    print("\nTRASH-In test finished.")

