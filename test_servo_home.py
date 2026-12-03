
import time
import board
import busio
from adafruit_pca9685 import PCA9685


# ==========================================
# TRASH-In SERVO HOME POSITION
# ==========================================

ROTATION_CHANNEL = 0
TILT_CHANNEL = 15

ROTATION_HOME = 0
TILT_HOME = 85

FREQUENCY = 50

MIN_PULSE_US = 1000
MAX_PULSE_US = 2000
MAX_ANGLE = 270

SETTLE_TIME = 2.0


def angle_to_duty(angle):

    pulse_us = MIN_PULSE_US + (
        angle / MAX_ANGLE
    ) * (MAX_PULSE_US - MIN_PULSE_US)

    period_us = 1_000_000 / FREQUENCY

    return int(
        (pulse_us / period_us) * 65535
    )


def move_servo(pca, channel, angle):

    pca.channels[channel].duty_cycle = (
        angle_to_duty(angle)
    )

    print(
        f"Channel {channel}: "
        f"{angle} degrees"
    )


def main():

    i2c = None
    pca = None

    try:

        print("=" * 45)
        print("TRASH-In SERVO HOME POSITION TEST")
        print("=" * 45)

        print("Rotation home:", ROTATION_HOME)
        print("Tilt home:", TILT_HOME)

        input(
            "\nCheck that the tray can move freely.\n"
            "Type HOME to continue: "
        )

        i2c = busio.I2C(
            board.SCL,
            board.SDA
        )

        pca = PCA9685(i2c)
        pca.frequency = FREQUENCY

        print("\nMoving tilt servo first...")

        move_servo(
            pca,
            TILT_CHANNEL,
            TILT_HOME
        )

        time.sleep(SETTLE_TIME)

        print("\nMoving rotation servo...")

        move_servo(
            pca,
            ROTATION_CHANNEL,
            ROTATION_HOME
        )

        time.sleep(SETTLE_TIME)

        print("\nHOME POSITION COMMANDS COMPLETED.")

        print(
            "Rotation: 0 degrees | Channel 0"
        )

        print(
            "Tilt: 85 degrees | Channel 15"
        )

        print(
            "\nInspect the tray physically "
            "before proceeding."
        )

    finally:

        if pca is not None:

            for channel in (
                ROTATION_CHANNEL,
                TILT_CHANNEL
            ):

                pca.channels[channel].duty_cycle = 0

            pca.deinit()

        if i2c is not None:
            i2c.deinit()

        print("\nServo signals disabled.")
        print("Test finished.")


if __name__ == "__main__":
    main()
