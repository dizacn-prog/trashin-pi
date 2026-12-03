import csv
import json
import sys
from pathlib import Path

# Add the main TRASH_In folder to Python's import path
PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR))

from ai.classifier import classify_image

# Test images are in the main TRASH_In folder
TEST_DIR = PROJECT_DIR / "test_images"

REPORT_PATH = TEST_DIR / "TRASH_In_batch_test_results.csv"

EXPECTED_CLASSES = {
    "biodegradable": "Biodegradable Waste",
    "glass_bottle": "Glass Bottle",
    "plastic_bottle": "Plastic Bottle",
    "residual": "Residual Waste",
    "tin_can": "Tin Can",
    "unsupported_other": "Unsupported"
}

IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".webp",
    ".bmp", ".tif", ".tiff"
}


# ==========================================
# VERIFY TEST FOLDER
# ==========================================

if not TEST_DIR.exists():
    raise FileNotFoundError(
        f"Test folder not found: {TEST_DIR}"
    )

images = sorted([
    path for path in TEST_DIR.iterdir()
    if path.is_file()
    and path.suffix.lower() in IMAGE_EXTENSIONS
])


if not images:
    raise ValueError("No test images found.")


# ==========================================
# CLASSIFY ALL IMAGES
# ==========================================

results = []

print("\nTRASH-In BATCH CLASSIFICATION TEST")
print("=" * 65)

for image_path in images:

    # Determine expected class from filename
    prefix = image_path.stem.split("_")

    expected_class = None

    for category, class_name in EXPECTED_CLASSES.items():

        if image_path.name.lower().startswith(
            category.lower() + "_"
        ):
            expected_class = class_name
            break

    if expected_class is None:
        print(f"\nSKIPPED: Unknown category: {image_path.name}")
        continue

    print(f"\nTesting: {image_path.name}")

    try:

        result = classify_image(image_path)

        predicted = result["predicted_class"]
        confidence = result["confidence_percentage"]
        decision = result["decision"]

        correct = predicted == expected_class

        results.append({
            "Image": image_path.name,
            "Expected Class": expected_class,
            "Predicted Class": predicted,
            "Confidence (%)": confidence,
            "Decision": decision,
            "Correct": correct,
            "Class Probabilities": json.dumps(
                result["class_probabilities"]
            )
        })

        print("Expected:", expected_class)
        print("Predicted:", predicted)
        print(f"Confidence: {confidence:.2f}%")
        print("Decision:", decision)
        print("Correct:", "YES" if correct else "NO")

    except Exception as error:

        print("ERROR:", error)


# ==========================================
# GENERATE SUMMARY
# ==========================================

if not results:
    raise RuntimeError("No images were successfully tested.")

correct_count = sum(
    row["Correct"] for row in results
)

incorrect_count = len(results) - correct_count

accuracy = (
    correct_count / len(results)
) * 100

print("\n" + "=" * 65)
print("BATCH TEST SUMMARY")
print("=" * 65)

print("Images tested:", len(results))
print("Correct predictions:", correct_count)
print("Incorrect predictions:", incorrect_count)
print(f"Classification accuracy: {accuracy:.2f}%")

print("\nRESULTS PER IMAGE")
print("-" * 65)

for row in results:

    print(
        f"{row['Image']:35s} | "
        f"{row['Predicted Class']:23s} | "
        f"{row['Confidence (%)']:6.2f}% | "
        f"{row['Decision']}"
    )


# ==========================================
# SAVE CSV REPORT
# ==========================================

fieldnames = [
    "Image",
    "Expected Class",
    "Predicted Class",
    "Confidence (%)",
    "Decision",
    "Correct",
    "Class Probabilities"
]

with open(
    REPORT_PATH,
    "w",
    newline="",
    encoding="utf-8"
) as file:

    writer = csv.DictWriter(
        file,
        fieldnames=fieldnames
    )

    writer.writeheader()
    writer.writerows(results)


print("\n" + "=" * 65)
print("BATCH TEST COMPLETED")
print("=" * 65)

print("Report saved to:")
print(REPORT_PATH)
