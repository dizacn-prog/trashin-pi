
import lgpio
import time
import statistics
import json
from pathlib import Path
from datetime import datetime

# ==========================================
# TRASH-In LC2 - PLASTIC BOTTLE CALIBRATION
# ==========================================

DT = 23
SCK = 24

CATEGORY = "Plastic Bottle"
CATEGORY_KEY = "plastic_bottle"

REFERENCE_WEIGHT_KG = 1.25
SAMPLE_COUNT = 30

CALIBRATION_FILE = (
    Path(__file__).resolve().parent
    / "calibration_lc2_plastic_bottle.json"
)

gpio = None


# ==========================================
# ORIGINAL WORKING HX711 READING FUNCTION
# ==========================================

def read_hx711(dt, sck):

    timeout = time.monotonic() + 2

    while lgpio.gpio_read(gpio, dt) == 1:

        if time.monotonic() > timeout:
            raise TimeoutError("HX711 not ready")

        time.sleep(0.001)

    value = 0

    # No additional sleep delays during pulses
    for _ in range(24):

        lgpio.gpio_write(gpio, sck, 1)

        value = (
            (value << 1)
            | lgpio.gpio_read(gpio, dt)
        )

        lgpio.gpio_write(gpio, sck, 0)

    # Channel A, gain 128
    lgpio.gpio_write(gpio, sck, 1)
    lgpio.gpio_write(gpio, sck, 0)

    # Signed 24-bit conversion
    if value & 0x800000:
        value -= 1 << 24

    return value


# ==========================================
# COLLECT RAW READINGS
# ==========================================

def collect_readings(count=SAMPLE_COUNT):

    readings = []
    attempts = 0

    while len(readings) < count:

        attempts += 1

        if attempts > count * 3:
            raise RuntimeError(
                "Too many invalid readings."
            )

        try:

            reading = read_hx711(DT, SCK)

            if reading in (-1, 0, -8388608, 8388607):

                print(
                    f"Invalid reading: {reading}"
                )

                time.sleep(0.1)
                continue

            readings.append(reading)

            print(
                f"Sample {len(readings):02d}/{count}: "
                f"{reading:>12}"
            )

        except TimeoutError:

            print("HX711 not ready. Retrying...")

        time.sleep(0.1)

    return readings


# ==========================================
# CALCULATE WEIGHT
# ==========================================

def calculate_weight(raw, offset, factor):

    return (raw - offset) / factor


# ==========================================
# MAIN CALIBRATION PROGRAM
# ==========================================

try:

    gpio = lgpio.gpiochip_open(0)

    lgpio.gpio_claim_input(gpio, DT)
    lgpio.gpio_claim_output(gpio, SCK, 0)

    print("=" * 60)
    print("TRASH-In LC2 - PLASTIC BOTTLE CALIBRATION")
    print("=" * 60)

    print(f"DT GPIO: {DT}")
    print(f"SCK GPIO: {SCK}")
    print(f"Reference weight: {REFERENCE_WEIGHT_KG} kg")
    print(f"Samples per measurement: {SAMPLE_COUNT}")

    # ======================================
    # PHASE 1: ZERO OFFSET
    # ======================================

    print("\nPHASE 1: ZERO OFFSET")
    print("-" * 60)

    print("Keep the collection bin installed.")
    print("Remove all objects from the bin.")
    print("Do not touch the weighing platform.")

    input("\nPress ENTER when the bin is empty.")

    print("\nWaiting for stabilization...")
    time.sleep(3)

    empty_readings = collect_readings()

    zero_offset = statistics.mean(empty_readings)

    empty_sd = statistics.stdev(empty_readings)

    print(f"\nZero offset: {zero_offset:.3f}")
    print(f"Baseline standard deviation: {empty_sd:.3f}")

    # ======================================
    # PHASE 2: REFERENCE WEIGHT
    # ======================================

    print("\nPHASE 2: REFERENCE WEIGHT")
    print("-" * 60)

    print("Gently place the 1.25 kg dumbbell")
    print("at the center of the collection bin.")
    print("Do not hold or touch the dumbbell.")

    input("\nPress ENTER when the weight is stable.")

    print("\nWaiting for stabilization...")
    time.sleep(3)

    loaded_readings = collect_readings()

    loaded_average = statistics.mean(loaded_readings)

    loaded_sd = statistics.stdev(loaded_readings)

    raw_difference = loaded_average - zero_offset

    if abs(raw_difference) < max(
        100, 10 * empty_sd, 10 * loaded_sd
    ):

        raise RuntimeError(
            "Insufficient or unstable weight response. "
            "Check mounting and repeat calibration."
        )

    calibration_factor = (
        raw_difference / REFERENCE_WEIGHT_KG
    )

    print(f"\nLoaded average: {loaded_average:.3f}")
    print(f"Loaded standard deviation: {loaded_sd:.3f}")
    print(f"Raw difference: {raw_difference:.3f}")

    print(
        f"Calibration factor: "
        f"{calibration_factor:.6f} counts/kg"
    )

    # ======================================
    # PHASE 3: ZERO VERIFICATION
    # ======================================

    print("\nPHASE 3: ZERO VERIFICATION")
    print("-" * 60)

    print("Remove the dumbbell from the bin.")

    input("\nPress ENTER when the bin is empty.")

    time.sleep(3)

    zero_check_readings = collect_readings()

    zero_check_average = statistics.mean(
        zero_check_readings
    )

    zero_check_kg = calculate_weight(
        zero_check_average,
        zero_offset,
        calibration_factor
    )

    print(
        f"\nZero verification: "
        f"{zero_check_kg:.4f} kg"
    )

    # ======================================
    # PHASE 4: REFERENCE VERIFICATION
    # ======================================

    print("\nPHASE 4: REFERENCE VERIFICATION")
    print("-" * 60)

    print("Place the 1.25 kg dumbbell again.")

    input("\nPress ENTER when the weight is stable.")

    time.sleep(3)

    verification_readings = collect_readings()

    verification_average = statistics.mean(
        verification_readings
    )

    measured_weight = calculate_weight(
        verification_average,
        zero_offset,
        calibration_factor
    )

    absolute_error_kg = abs(
        measured_weight - REFERENCE_WEIGHT_KG
    )

    percentage_error = (
        absolute_error_kg / REFERENCE_WEIGHT_KG
    ) * 100

    # ======================================
    # CALIBRATION SUMMARY
    # ======================================

    print("\n" + "=" * 60)
    print("CALIBRATION RESULTS - PLASTIC BOTTLE")
    print("=" * 60)

    print(f"Zero offset: {zero_offset:.3f}")

    print(
        f"Calibration factor: "
        f"{calibration_factor:.6f} counts/kg"
    )

    print(
        f"Zero verification: "
        f"{zero_check_kg:.4f} kg"
    )

    print(
        f"Reference weight: "
        f"{REFERENCE_WEIGHT_KG:.3f} kg"
    )

    print(
        f"Measured weight: "
        f"{measured_weight:.4f} kg"
    )

    print(
        f"Absolute error: "
        f"{absolute_error_kg * 1000:.2f} grams"
    )

    print(
        f"Percentage error: "
        f"{percentage_error:.4f}%"
    )

    # ======================================
    # SAVE CALIBRATION CONFIGURATION
    # ======================================

    calibration_data = {

        "load_cell": "LC2",
        "category": CATEGORY,
        "category_key": CATEGORY_KEY,

        "gpio_chip": 0,
        "dt_pin": DT,
        "sck_pin": SCK,

        "reference_weight_kg": REFERENCE_WEIGHT_KG,
        "sample_count": SAMPLE_COUNT,

        "zero_offset": zero_offset,
        "calibration_factor": calibration_factor,
        "calibration_factor_unit": "counts_per_kg",

        "empty_raw_average": zero_offset,
        "loaded_raw_average": loaded_average,

        "empty_raw_standard_deviation": empty_sd,
        "loaded_raw_standard_deviation": loaded_sd,

        "zero_verification_kg": zero_check_kg,
        "verification_weight_kg": measured_weight,

        "absolute_error_kg": absolute_error_kg,
        "percentage_error": percentage_error,

        "calibrated_at": (
            datetime.now().astimezone().isoformat()
        )
    }

    print("\nReview the calibration results above.")

    confirm = input(
        "Save calibration? (y/n): "
    ).strip().lower()

    if confirm == "y":

        with open(
            CALIBRATION_FILE,
            "w",
            encoding="utf-8"
        ) as file:

            json.dump(
                calibration_data,
                file,
                indent=4
            )

        print("\nCALIBRATION SAVED!")
        print(CALIBRATION_FILE)

    else:

        print("\nCalibration was not saved.")

    # ======================================
    # LIVE WEIGHT MONITORING
    # ======================================

    print("\nLIVE WEIGHT MONITORING")
    print("-" * 60)

    print("Add or remove objects to test the weight.")
    print("Press CTRL+C to stop.\n")

    while True:

        try:

            readings = []

            for _ in range(5):

                raw = read_hx711(DT, SCK)

                if raw not in (
                    -1, 0, -8388608, 8388607
                ):
                    readings.append(raw)

                time.sleep(0.1)

            if len(readings) < 5:

                print("Invalid measurement. Retrying...")
                continue

            average_raw = statistics.median(readings)

            weight_kg = calculate_weight(
                average_raw,
                zero_offset,
                calibration_factor
            )

            print(
                f"PLASTIC BOTTLE | "
                f"{weight_kg:>9.4f} kg | "
                f"{weight_kg * 1000:>9.2f} g"
            )

        except TimeoutError:

            print("PLASTIC BOTTLE: NOT READY")

        time.sleep(0.3)

except KeyboardInterrupt:

    print("\nCalibration stopped by user.")

except Exception as error:

    print(f"\nERROR: {error}")

finally:

    if gpio is not None:

        try:

            lgpio.gpio_write(gpio, SCK, 0)
            lgpio.gpio_free(gpio, DT)
            lgpio.gpio_free(gpio, SCK)

        except Exception:

            pass

        lgpio.gpiochip_close(gpio)

    print("GPIO resources released.")
