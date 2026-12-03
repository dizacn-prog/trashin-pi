from flask import Flask, render_template, jsonify
from kiosk_state import get_state

app = Flask(__name__)


@app.route("/")
def kiosk():
    return render_template("kiosk.html")


@app.route("/api/status")
def kiosk_status():
    response = jsonify(get_state())
    response.headers["Cache-Control"] = "no-store"
    return response


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=5001,
        debug=False
    )