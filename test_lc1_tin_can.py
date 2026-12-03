
import lgpio
import time

# ==========================================
# TRASH-In LC1 - TIN CAN
# Based on the previously working code
# ==========================================

DT = 27
SCK = 22

gpio = None


def read_hx711(dt, sck):

    timeout = time.monotonic() + 2

    # Wait for data-ready signal
    while lgpio.gpio_read(gpio, dt) == 1:

        if time.monotonic() > timeout:
            raise TimeoutError("HX711 not ready")

        time.sleep(0.001)

    value = 0

    # Read 24 bits WITHOUT additional sleep delays
    for _ in range(24):

        lgpio.gpio_write(gpio, sck, 1)

        value = (
            (value << 1)
            | lgpio.gpio_read(gpio, dt)
        )

        lgpio.gpio_write(gpio, sck, 0)

    # 25th pulse: Channel A, gain 128
    lgpio.gpio_write(gpio, sck, 1)
    lgpio.gpio_write(gpio, sck, 0)

    # Signed 24-bit conversion
    if value & 0x800000:
        value -= 1 << 24

    return value


try:

    gpio = lgpio.gpiochip_open(0)

    lgpio.gpio_claim_input(gpio, DT)
    lgpio.gpio_claim_output(gpio, SCK, 0)

    print("=" * 50)
    print("TRASH-In LC1 - TIN CAN")
    print("=" * 50)

    print("DT: GPIO 27")
    print("SCK: GPIO 22")

    input("\nPress ENTER to start.")

    print("\nApply gentle pressure to observe changes.")
    print("Press CTRL+C to stop.\n")

    while True:

        try:

            reading = read_hx711(DT, SCK)

            print(f"TIN CAN: {reading:>12}")

        except TimeoutError:

            print("TIN CAN: NOT READY")

        time.sleep(0.3)

except KeyboardInterrupt:

    print("\nTin Can test stopped.")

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
