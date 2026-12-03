import time
import math
import board
import busio

from adafruit_pca9685 import PCA9685


# ==========================================
# TRASH-In SERVO SORTING MODULE
# ==========================================

ROTATION_CHANNEL = 0
TILT_CHANNEL = 15

SERVO_FREQUENCY = 50

MIN_PULSE_US = 1000
MAX_PULSE_US = 2000
SERVO_MAX_ANGLE = 270

ROTATION_HOME = 0
TILT_HOME = 85

SERVO_SETTLE_TIME = 0.6
DUMP_HOLD_TIME = 0.8


# ==========================================
# WASTE CATEGORY BIN POSITIONS
# ==========================================

BIN_POSITIONS = {
    "Plastic Bottle": {
        "rotation": 0,
        "tilt": 185
    },

    "Glass Bottle": {
        "rotation": 175,
        "tilt": 0
    },

    "Tin Can": {
        "rotation": 85,
        "tilt": 185
    },

    "Residual Waste": {
        "rotation": 0,
        "tilt": 3 
    },

    "Biodegradable Waste": {
        "rotation": 240,
        "tilt": 170
    }
}


# ==========================================
# WASTE SORTER
# ==========================================

class WasteSorter:

    def __init__(self):

        self.i2c = None
        self.pca = None
        self.homed = False
        self.faulted = False

        try:

            self.i2c = busio.I2C(
                board.SCL,
                board.SDA
            )

            self.pca = PCA9685(self.i2c)

            self.pca.frequency = SERVO_FREQUENCY

            self.disable_signals()

            print("TRASH-In servo controller initialized.")
            print("Rotation servo: Channel 0")
            print("Tilt servo: Channel 15")
            print("Waiting for homing command.")

        except Exception:

            self.close()
            raise


    # ======================================
    # CONVERT ANGLE TO PWM DUTY CYCLE
    # ======================================

    @staticmethod
    def angle_to_duty(angle):

        angle = float(angle)

        if (
            not math.isfinite(angle)
            or not 0 <= angle <= SERVO_MAX_ANGLE
        ):

            raise ValueError(
                "Servo angle is outside the allowed range."
            )

        pulse_us = MIN_PULSE_US + (
            angle / SERVO_MAX_ANGLE
        ) * (
            MAX_PULSE_US - MIN_PULSE_US
        )

        period_us = (
            1_000_000 / SERVO_FREQUENCY
        )

        return int(
            (pulse_us / period_us) * 65535
        )


    # ======================================
    # MOVE SERVO
    # ======================================

    def move_servo(self, channel, angle):

        if self.pca is None:

            raise RuntimeError(
                "Servo controller is unavailable."
            )

        if channel not in (
            ROTATION_CHANNEL,
            TILT_CHANNEL
        ):

            raise ValueError(
                "Invalid servo channel."
            )

        self.pca.channels[
            channel
        ].duty_cycle = self.angle_to_duty(angle)

        print(
            f"Servo CH{channel} -> {angle} degrees"
        )


    # ======================================
    # RETURN TO HOME POSITION
    # ======================================

    def home(self):

        if self.faulted:

            raise RuntimeError(
                "Inspect mechanism before restarting."
            )

        self.homed = False

        try:

            print("Moving tray to home position...")

            self.move_servo(
                TILT_CHANNEL,
                TILT_HOME
            )

            time.sleep(SERVO_SETTLE_TIME)

            self.move_servo(
                ROTATION_CHANNEL,
                ROTATION_HOME
            )

            time.sleep(SERVO_SETTLE_TIME)

            self.homed = True

            print("Tray home command completed.")

        except BaseException:

            self.faulted = True
            self.disable_signals()
            raise


    # ======================================
    # SORT ONE WASTE ITEM
    # ======================================

    def sort(self, category):

        if category not in BIN_POSITIONS:

            raise ValueError(
                f"Unsupported sorting category: {category}"
            )

        if not self.homed or self.faulted:

            raise RuntimeError(
                "Sorter is not ready."
            )

        positions = BIN_POSITIONS[category]

        self.homed = False

        try:

            print("\n" + "=" * 45)
            print(f"SORTING: {category}")
            print("=" * 45)

            # 1. Rotate toward the selected bin.

            self.move_servo(
                ROTATION_CHANNEL,
                positions["rotation"]
            )

            time.sleep(SERVO_SETTLE_TIME)

            # 2. Tilt to release the waste.

            self.move_servo(
                TILT_CHANNEL,
                positions["tilt"]
            )

            time.sleep(DUMP_HOLD_TIME)

            # 3. Return tilt to home.

            self.move_servo(
                TILT_CHANNEL,
                TILT_HOME
            )

            time.sleep(SERVO_SETTLE_TIME)

            # 4. Return rotation to home.

            self.move_servo(
                ROTATION_CHANNEL,
                ROTATION_HOME
            )

            time.sleep(SERVO_SETTLE_TIME)

            self.homed = True

            print("Sorting command sequence completed.")
            print("=" * 45)

        except BaseException:

            self.faulted = True
            self.homed = False

            self.disable_signals()

            print("Sorting interrupted.")
            print("Inspect the mechanism before restarting.")

            raise


    # ======================================
    # DISABLE SERVO SIGNALS
    # ======================================

    def disable_signals(self):

        self.homed = False

        if self.pca is not None:

            for channel in (
                ROTATION_CHANNEL,
                TILT_CHANNEL
            ):

                try:

                    self.pca.channels[
                        channel
                    ].duty_cycle = 0

                except Exception as error:

                    print(
                        f"Servo shutdown error: {error}"
                    )


    # ======================================
    # RELEASE HARDWARE RESOURCES
    # ======================================

    def close(self):

        self.disable_signals()

        if self.pca is not None:

            try:
                self.pca.deinit()
            finally:
                self.pca = None

        if self.i2c is not None:

            try:
                self.i2c.deinit()
            finally:
                self.i2c = None

        print("Servo controller released.")
