import time
import json
import math
import statistics
import lgpio

from pathlib import Path


# ==========================================
# TRASH-In WEIGHING MODULE
# ==========================================

BASE_DIR = Path(__file__).resolve().parent

LOAD_CELLS = {
    "Tin Can": {
        "dt": 27,
        "sck": 22,
        "calibration": "calibration_lc1_tin_can.json"
    },

    "Plastic Bottle": {
        "dt": 23,
        "sck": 24,
        "calibration": "calibration_lc2_plastic_bottle.json"
    }
}

SAMPLE_COUNT = 10
MAX_ATTEMPTS = 5

# Preliminary stability tolerance.
# This is not a guarantee of measurement accuracy.

STABILITY_TOLERANCE_KG = 0.005


class WasteWeighing:

    def __init__(self):

        self.gpio = None
        self.cells = {}
        self.claimed_pins = []

        try:

            for category, config in LOAD_CELLS.items():

                path = BASE_DIR / config["calibration"]

                with open(path, "r") as file:
                    calibration = json.load(file)

                factor = float(
                    calibration["calibration_factor"]
                )

                if not math.isfinite(factor) or factor == 0:
                    raise ValueError(
                        f"Invalid calibration factor: {category}"
                    )

                self.cells[category] = {
                    "dt": config["dt"],
                    "sck": config["sck"],
                    "factor": factor,
                    "zero_offset": float(
                        calibration["zero_offset"]
                    )
                }

            self.gpio = lgpio.gpiochip_open(0)

            for category, cell in self.cells.items():

                lgpio.gpio_claim_input(
                    self.gpio,
                    cell["dt"]
                )

                self.claimed_pins.append(cell["dt"])

                lgpio.gpio_claim_output(
                    self.gpio,
                    cell["sck"],
                    0
                )

                self.claimed_pins.append(cell["sck"])

                print(f"Load cell initialized: {category}")

            time.sleep(1)

            print("Weighing module initialized.")
            print("WARNING: Installed-bin accuracy is provisional.")

        except BaseException:

            self.close()
            raise


    # ======================================
    # READ RAW HX711 VALUE
    # ======================================

    def read_raw(self, category):

        cell = self.cells[category]

        dt = cell["dt"]
        sck = cell["sck"]

        deadline = time.monotonic() + 2

        while lgpio.gpio_read(self.gpio, dt) == 1:

            if time.monotonic() > deadline:
                raise TimeoutError(
                    f"HX711 not ready: {category}"
                )

            time.sleep(0.001)

        value = 0

        try:

            for _ in range(24):

                lgpio.gpio_write(
                    self.gpio, sck, 1
                )

                value = (
                    (value << 1)
                    | lgpio.gpio_read(self.gpio, dt)
                )

                lgpio.gpio_write(
                    self.gpio, sck, 0
                )

            # Channel A, gain 128.

            lgpio.gpio_write(
                self.gpio, sck, 1
            )

            lgpio.gpio_write(
                self.gpio, sck, 0
            )

        finally:

            lgpio.gpio_write(
                self.gpio, sck, 0
            )

        if value & 0x800000:
            value -= 1 << 24

        return value


    # ======================================
    # COLLECT FILTERED RAW READINGS
    # ======================================

    def collect_samples(self, category):

        readings = []

        for _ in range(SAMPLE_COUNT * 3):

            try:

                raw = self.read_raw(category)

                if raw not in (
                    -1,
                    0,
                    -8388608,
                    8388607
                ):

                    readings.append(raw)

            except TimeoutError:

                print(f"Retrying {category} reading...")

            if len(readings) >= SAMPLE_COUNT:
                break

            time.sleep(0.1)

        if len(readings) < SAMPLE_COUNT:

            raise RuntimeError(
                f"Insufficient valid readings: {category}"
            )

        return readings


    # ======================================
    # GET STABLE RAW READING
    # ======================================

    def get_stable_raw(self, category):

        factor = abs(
            self.cells[category]["factor"]
        )

        for attempt in range(1, MAX_ATTEMPTS + 1):

            readings = self.collect_samples(category)

            median_raw = statistics.median(readings)

            spread_kg = (
                max(readings) - min(readings)
            ) / factor

            print(
                f"{category} | "
                f"Attempt {attempt}/{MAX_ATTEMPTS} | "
                f"Spread: {spread_kg * 1000:.2f} g"
            )

            if spread_kg <= STABILITY_TOLERANCE_KG:

                return median_raw

            time.sleep(0.5)

        raise RuntimeError(
            f"Unstable weight measurement: {category}"
        )


    # ======================================
    # TARE EMPTY COLLECTION BIN
    # ======================================

    def tare(self, category):

        print(f"\nTaring {category} bin...")

        raw = self.get_stable_raw(category)

        self.cells[category]["zero_offset"] = raw

        print(f"New zero offset: {raw:.3f}")
        print("Empty-bin reference established: 0.000 kg")

        return raw


    # ======================================
    # READ STABLE WEIGHT IN KILOGRAMS
    # ======================================

    def get_stable_weight(self, category):

        raw = self.get_stable_raw(category)

        cell = self.cells[category]

        weight = (
            raw - cell["zero_offset"]
        ) / cell["factor"]

        if not math.isfinite(weight):

            raise RuntimeError(
                f"Invalid weight: {category}"
            )

        print(
            f"{category} | "
            f"Approximate weight: {weight:.4f} kg"
        )

        return weight


    # ======================================
    # RELEASE GPIO RESOURCES
    # ======================================

    def close(self):

        if self.gpio is not None:

            for cell in self.cells.values():

                try:

                    if cell["sck"] in self.claimed_pins:

                        lgpio.gpio_write(
                            self.gpio,
                            cell["sck"],
                            0
                        )

                except Exception:
                    pass

            for pin in self.claimed_pins:

                try:

                    lgpio.gpio_free(
                        self.gpio,
                        pin
                    )

                except Exception:
                    pass

            lgpio.gpiochip_close(self.gpio)

            self.gpio = None
            self.claimed_pins = []

        print("Weighing module released.")
