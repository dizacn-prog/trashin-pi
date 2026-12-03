import json
from pathlib import Path

import numpy as np
from PIL import Image

from ai_edge_litert.interpreter import Interpreter


# =====================================================
# PATH CONFIGURATION
# =====================================================

AI_DIR = Path(__file__).resolve().parent

MODEL_PATH = AI_DIR / "models" / "TRASH_In_final_float32.tflite"
CLASS_NAMES_PATH = AI_DIR / "class_names.json"
MODEL_CONFIG_PATH = AI_DIR / "model_config.json"


# =====================================================
# CONFIGURATION
# =====================================================

with open(CLASS_NAMES_PATH, "r", encoding="utf-8") as file:
    class_data = json.load(file)

CLASS_NAMES = class_data["class_names"]

with open(MODEL_CONFIG_PATH, "r", encoding="utf-8") as file:
    MODEL_CONFIG = json.load(file)

IMAGE_SIZE = tuple(MODEL_CONFIG["input_size"])

# Final operating threshold
CONFIDENCE_THRESHOLD = 0.80

UNSUPPORTED_INDEX = CLASS_NAMES.index("Unsupported")


# =====================================================
# LOAD TFLITE MODEL
# =====================================================

if not MODEL_PATH.exists():
    raise FileNotFoundError(
        f"AI model not found: {MODEL_PATH}"
    )

interpreter = Interpreter(
    model_path=str(MODEL_PATH)
)

interpreter.allocate_tensors()

input_details = interpreter.get_input_details()
output_details = interpreter.get_output_details()

input_index = input_details[0]["index"]
output_index = output_details[0]["index"]

print("TRASH-In AI CLASSIFIER INITIALIZED")


# =====================================================
# IMAGE PREPROCESSING
# Accepts:
# 1. NumPy camera frame
# 2. Image file path (for independent testing)
# =====================================================

def preprocess_image(image_source):

    if isinstance(image_source, np.ndarray):

        image_array = np.asarray(
            image_source,
            dtype=np.float32
        )

        if (
            image_array.ndim != 3
            or image_array.shape[2] < 3
        ):
            raise ValueError(
                "Invalid camera image format."
            )

        image_array = image_array[:, :, :3]

    else:

        with Image.open(image_source) as image:

            image = image.convert("RGB")

            image_array = np.asarray(
                image,
                dtype=np.float32
            )

    original_height, original_width, _ = image_array.shape

    target_height, target_width = IMAGE_SIZE

    # TensorFlow-compatible bilinear resizing.

    y = (
        (np.arange(target_height, dtype=np.float32) + 0.5)
        * original_height / target_height
    ) - 0.5

    x = (
        (np.arange(target_width, dtype=np.float32) + 0.5)
        * original_width / target_width
    ) - 0.5

    y = np.clip(y, 0, original_height - 1)
    x = np.clip(x, 0, original_width - 1)

    y0 = np.floor(y).astype(np.int32)
    x0 = np.floor(x).astype(np.int32)

    y1 = np.minimum(y0 + 1, original_height - 1)
    x1 = np.minimum(x0 + 1, original_width - 1)

    y_weight = (y - y0)[:, None, None]
    x_weight = (x - x0)[None, :, None]

    top_left = image_array[y0[:, None], x0[None, :]]
    top_right = image_array[y0[:, None], x1[None, :]]

    bottom_left = image_array[y1[:, None], x0[None, :]]
    bottom_right = image_array[y1[:, None], x1[None, :]]

    top = (
        top_left * (1 - x_weight)
        + top_right * x_weight
    )

    bottom = (
        bottom_left * (1 - x_weight)
        + bottom_right * x_weight
    )

    resized = (
        top * (1 - y_weight)
        + bottom * y_weight
    )

    # MobileNetV2 normalization.

    resized = (resized / 127.5) - 1.0

    resized = np.expand_dims(resized, axis=0)

    return resized.astype(np.float32)


# =====================================================
# CLASSIFICATION
# =====================================================

def classify_image(image_source):

    image_array = preprocess_image(image_source)

    interpreter.set_tensor(
        input_index,
        image_array
    )

    interpreter.invoke()

    predictions = interpreter.get_tensor(
        output_index
    )[0]

    predicted_index = int(np.argmax(predictions))

    predicted_class = CLASS_NAMES[predicted_index]

    confidence = float(predictions[predicted_index])

    if predicted_index == UNSUPPORTED_INDEX:

        decision = "UNSUPPORTED"

    elif confidence < CONFIDENCE_THRESHOLD:

        decision = "REVIEW"

    else:

        decision = "ELIGIBLE_FOR_VALIDATION"

    probabilities = {
        CLASS_NAMES[index]: float(probability)
        for index, probability in enumerate(predictions)
    }

    return {
        "predicted_class": predicted_class,
        "class_index": predicted_index,
        "confidence": confidence,
        "confidence_percentage": round(
            confidence * 100, 2
        ),
        "decision": decision,
        "class_probabilities": probabilities
    }


# =====================================================
# INDEPENDENT FILE TESTING
# =====================================================

if __name__ == "__main__":

    print("\nTRASH-In AI CLASSIFIER TEST")

    image_path = input(
        "Enter test image path: "
    ).strip().strip('"')

    if not Path(image_path).exists():

        print("ERROR: Image does not exist.")

    else:

        result = classify_image(image_path)

        print("\nCLASSIFICATION RESULT")

        print(
            "Predicted Class:",
            result["predicted_class"]
        )

        print(
            "Confidence:",
            result["confidence_percentage"],
            "%"
        )

        print(
            "Decision:",
            result["decision"]
        )

        print("\nCLASS PROBABILITIES")

        for name, probability in (
            result["class_probabilities"].items()
        ):

            print(
                f"{name}: {probability * 100:.2f}%"
            )
