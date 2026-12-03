import lgpio
import time

# Raspberry Pi GPIO pins
LOADCELLS = {
    "LC1": {"DT": 27, "SCK": 22},
    "LC2": {"DT": 23, "SCK": 24},
    "LC3": {"DT": 5,  "SCK": 6},
}

# Open GPIO chip
h = lgpio.gpiochip_open(0)

try:
    # Configure pins
    for name, pins in LOADCELLS.items():
        lgpio.gpio_claim_input(h, pins["DT"])
        lgpio.gpio_claim_output(h, pins["SCK"], 0)

    def read_hx711(dt, sck):
        # Wait until HX711 is ready
        timeout = time.monotonic() + 2

        while lgpio.gpio_read(h, dt) == 1:
            if time.monotonic() > timeout:
                raise TimeoutError("HX711 not ready")

            time.sleep(0.001)

        value = 0

        # Read 24 bits
        for _ in range(24):
            lgpio.gpio_write(h, sck, 1)

            # HX711 data becomes valid after clock pulse
            value = (value << 1) | lgpio.gpio_read(h, dt)

            lgpio.gpio_write(h, sck, 0)

        # 25th pulse:
        # Select Channel A, gain 128
        lgpio.gpio_write(h, sck, 1)
        lgpio.gpio_write(h, sck, 0)

        # Convert signed 24-bit value
        if value & 0x800000:
            value -= 1 << 24

        return value

    print("HX711 test")
    print("Ctrl+C to stop\n")

    while True:
        readings = {}

        for name, pins in LOADCELLS.items():
            try:
                readings[name] = read_hx711(
                    pins["DT"],
                    pins["SCK"]
                )
            except TimeoutError:
                readings[name] = "NOT READY"

        print(
            f"LC1: {readings['LC1']:>10} | "
            f"LC2: {readings['LC2']:>10} | "
            f"LC3: {readings['LC3']:>10}"
        )

        time.sleep(0.5)

except KeyboardInterrupt:
    print("\nStopped.")

finally:
    # Return pins to safe state
    for name, pins in LOADCELLS.items():
        try:
            lgpio.gpio_free(h, pins["DT"])
            lgpio.gpio_free(h, pins["SCK"])
        except:
            pass

    lgpio.gpiochip_close(h)
