# TRASH-In — Raspberry Pi side

The Pi now does **two things only**, in two processes:

| Process | File | Job |
|---|---|---|
| Sorter | `python main.py` | camera → AI → servos → load cells → queue the result |
| Kiosk screen | `python kiosk_app.py` | shows the state on the touchscreen (`http://127.0.0.1:5001`) |

Everything else is gone from the Pi: no database, no login, no dashboard.
Finished sorts go to the web system (`trashin-web`) over its REST API.

```
main.py ──enqueue──> outbox/*.json ──sync_client (background thread)──> POST /api/events.php
```

## Setup

1. Copy these files over your project (keep a backup first).
2. On the website, register the kiosk (**My Kiosks**) and copy the key. It is shown once.
3. `cp .env.example .env` and fill in the three values. The Kiosk ID must match the one on the website.
4. Run `python main.py` and `python kiosk_app.py`.

At startup `main.py` asks the server whether the Kiosk ID and key are accepted and prints the answer.
A wrong key does **not** stop sorting; see the table below.

## What happens to each sort

| Server answer | Result |
|---|---|
| 201 saved / 200 already saved | removed from the queue |
| 401 wrong Kiosk ID or key, 403 kiosk disabled | **kept** in `outbox/`, retried every 60 s. Nothing is saved on the server. Fix the key and it uploads by itself. |
| 422 / 409 / 400 refused | moved to `outbox/rejected/` so it can't block the rest |
| Wi-Fi down, server error | kept, retried with growing delay (2 s up to 60 s), in order |

A reboot or power cut loses nothing: queued sorts are files on disk. Repeats are safe because the server ignores a repeated `event_id`.
The Pi sends weights and counts only. **Peso value is calculated by the server** from the owner's current rates.

## Delete from the repo

These now live in the web system, or are old prototypes:

```
git rm app.py models.py extensions.py init_db.py create_operator.py \
       transaction_service.py test_transaction_service.py \
       main_integrated.py main_backup.py object_detector_backup.py test.py \
       templates/base.html templates/login.html templates/dashboard.html \
       templates/transaction_history.html templates/kiosk_backup.html \
       static/css/app.css static/js/app.js README.txt tray_alignment_check.jpg
```

Also delete `instance/` (the old SQLite file) from the Pi once you've copied anything you want from it.
Keep your calibration `.json` files; they aren't in GitHub.

## What changed

* `main.py` — only the recording part: the SQLite recorder became `RemoteRecorder`, which queues an event; startup creates the uploader and shutdown closes it. Camera, AI, servo, weighing and removal logic are untouched, including the stuck-in-COMPLETED fix.
* **new** `sync_client.py` — queue + upload + retry (standard library only).
* **new** `config.py` — reads `.env`.
* **new** `.env.example`, tests, this file.

No new pip packages are needed. You can uninstall Flask-SQLAlchemy, Flask-Login and Werkzeug from the Pi's venv if you want (Flask itself is still used by the kiosk screen).

## Tests (no hardware needed)

```
python test_sync_client.py   # queue/retry/auth behaviour against a fake server
python test_upload_flow.py   # runs the real main.py with fake camera/servo/load cell
```

## Not tested yet

* On a real Pi with the real camera, servos and load cells.
* Against your actual PHP site; tests use a fake server that returns the same status codes as `api/events.php`.
  Do one real sort, or `curl -H "X-Kiosk-Code: …" -H "X-Kiosk-Key: …" https://YOURSITE/api/ping.php`, to confirm.
