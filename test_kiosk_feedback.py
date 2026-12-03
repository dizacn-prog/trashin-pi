import time
from kiosk_state import update_state


def show(state, category=None, duration=3):
    update_state(state, category)

    print(
        f"STATE: {state.upper()} | "
        f"CATEGORY: {category or 'None'}"
    )

    time.sleep(duration)


try:

    show("starting", duration=2)

    show("ready", duration=5)

    show("detecting", duration=2)

    show("classifying", duration=3)

    show("identified", "Plastic Bottle", 3)

    show("sorting", "Plastic Bottle", 4)

    show("recording", "Plastic Bottle", 3)

    show("completed", "Plastic Bottle", 5)

    show("ready", duration=5)

    show("detecting", duration=2)

    show("classifying", duration=3)

    show("retrying", duration=3)

    show("uncertain", duration=5)

    show("ready", duration=5)

    show("classifying", duration=3)

    show("unsupported", duration=5)

    show("ready", duration=5)

    show("fault", duration=5)

    print("\nAll simulated feedback states tested.")

finally:

    update_state("starting")