"""Kiosk settings: where the web system is and who this kiosk is.

Values are read from a `.env` file next to this script (never committed),
and real environment variables override the file.

    TRASHIN_API_URL     e.g. https://junkshop.example.com   (no trailing /api)
    TRASHIN_KIOSK_CODE  e.g. TRASH-IN-001  (same Kiosk ID registered on the website)
    TRASHIN_KIOSK_KEY   the secret key shown once on the website's My Kiosks page
"""

import os

from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"


def _read_env_file(path):

    values = {}

    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return values

    for line in text.splitlines():

        line = line.strip()

        if not line or line.startswith("#") or "=" not in line:
            continue

        name, _, value = line.partition("=")

        value = value.strip()

        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]

        values[name.strip()] = value

    return values


def load_config():

    file_values = _read_env_file(ENV_FILE)

    def get(name, default=""):
        return (os.environ.get(name) or file_values.get(name) or default).strip()

    return {
        "api_url": get("TRASHIN_API_URL").rstrip("/"),
        "kiosk_code": get("TRASHIN_KIOSK_CODE", "TRASH-IN-001").upper(),
        "kiosk_key": get("TRASHIN_KIOSK_KEY"),
    }
