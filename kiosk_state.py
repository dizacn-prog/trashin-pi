
import json
import os
import tempfile

from pathlib import Path
from datetime import datetime, timezone


BASE_DIR = Path(__file__).resolve().parent
STATE_FILE = BASE_DIR / "kiosk_state.json"


def update_state(state, category=None):

    data = {
        "state": state,
        "category": category,
        "controller_pid": os.getpid(),
        "updated_at": datetime.now(
            timezone.utc
        ).isoformat()
    }

    fd, temporary_path = tempfile.mkstemp(
        dir=BASE_DIR,
        suffix=".tmp"
    )

    try:

        with os.fdopen(
            fd, "w", encoding="utf-8"
        ) as file:

            json.dump(data, file)

        os.replace(
            temporary_path,
            STATE_FILE
        )

    finally:

        if os.path.exists(temporary_path):
            os.remove(temporary_path)


def get_state():

    try:

        with open(
            STATE_FILE, "r", encoding="utf-8"
        ) as file:

            data = json.load(file)

        pid = data.get("controller_pid")

        if type(pid) is not int or pid <= 0:

            return {
                "state": "starting",
                "category": None
            }

        os.kill(pid, 0)

        process_path = Path(
            f"/proc/{pid}/cmdline"
        )

        arguments = process_path.read_bytes().split(
            b"\x00"
        )

        if not any(
            Path(os.fsdecode(argument)).name == "main.py"
            for argument in arguments
            if argument
        ):

            return {
                "state": "fault",
                "category": None
            }

        return data

    except FileNotFoundError:

        return {
            "state": "starting",
            "category": None
        }

    except (
        OSError,
        ValueError,
        TypeError,
        AttributeError
    ):

        return {
            "state": "fault",
            "category": None
        }
