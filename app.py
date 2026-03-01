from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from functools import wraps
import json
import socket
import threading
import time
import hashlib
import os
from datetime import datetime

import os as _os
_BASE = _os.path.dirname(_os.path.abspath(__file__))
app = Flask(__name__,
            template_folder=_os.path.join(_BASE, "templates"),
            static_folder=_os.path.join(_BASE, "static"))
app.secret_key = os.environ.get("SECRET_KEY", "sentinel-change-this-in-production-xyz")

# ─── CONFIG ─────────────────────────────────────────────────────────────────
ARDUINO_IP   = "192.168.18.28"   # Change to your Arduino/W5500 IP
ARDUINO_PORT = 8080              # Change to your Arduino listening port
TCP_TIMEOUT  = 8                 # seconds

# ─── USERS (password is sha256 hashed) ──────────────────────────────────────
USERS = {
    "admin": hashlib.sha256("admin123".encode()).hexdigest(),
    "user1": hashlib.sha256("pass1234".encode()).hexdigest(),
}

# ─── IN-MEMORY STATE (fallback when Arduino offline) ────────────────────────
system_state = {
    "alarm":   False,
    "locked":  True,
    "voltage": 12.0,
    "tamper":  False,
    "online":  False,
    "last_seen": None,
}

event_log = []  # list of dicts

# ─── HELPERS ────────────────────────────────────────────────────────────────
def log_event(user, action, result="OK"):
    event_log.insert(0, {
        "ts":     datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "user":   user,
        "action": action,
        "result": result,
    })
    if len(event_log) > 200:
        event_log.pop()

def send_arduino(cmd: str) -> dict:
    """Send a command string to Arduino over TCP and return parsed JSON response."""
    try:
        with socket.create_connection((ARDUINO_IP, ARDUINO_PORT), timeout=TCP_TIMEOUT) as s:
            s.sendall((cmd + "\n").encode())
            data = b""
            s.settimeout(TCP_TIMEOUT)
            while True:
                try:
                    chunk = s.recv(1024)
                    if not chunk:
                        break
                    data += chunk
                    stripped = data.decode(errors="ignore").strip()
                    if stripped.startswith("{") and stripped.endswith("}"):
                        break
                except socket.timeout:
                    break
            raw = data.decode(errors="ignore").strip()
            print(f"[Arduino RAW] {repr(raw)}", flush=True)
            response = json.loads(raw)
            system_state["online"]    = True
            system_state["last_seen"] = datetime.now().strftime("%H:%M:%S")
            return {"ok": True, "data": response}
    except (ConnectionRefusedError, socket.timeout, OSError) as e:
        system_state["online"] = False
        return {"ok": False, "error": str(e)}
    except json.JSONDecodeError as e:
        system_state["online"] = False
        print(f"[Arduino JSON ERROR] {e} — raw: {repr(data)}", flush=True)
        return {"ok": False, "error": f"Bad JSON: {e}"}

def poll_status():
    """Background thread: poll Arduino every 5 s for status."""
    while True:
        resp = send_arduino("STATUS")
        if resp["ok"]:
            d = resp["data"]
            system_state.update({
                "alarm":   d.get("alarm",   system_state["alarm"]),
                "locked":  d.get("locked",  system_state["locked"]),
                "voltage": d.get("voltage", system_state["voltage"]),
                "tamper":  d.get("tamper",  system_state["tamper"]),
            })
        time.sleep(5)

# ─── AUTH ────────────────────────────────────────────────────────────────────
def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user" not in session:
            return redirect(url_for("login_page"))
        return f(*args, **kwargs)
    return decorated

# ─── ROUTES ─────────────────────────────────────────────────────────────────
@app.route("/")
def index():
    if "user" not in session:
        return redirect(url_for("login_page"))
    return redirect(url_for("dashboard"))

@app.route("/login", methods=["GET"])
def login_page():
    return render_template("login.html")

@app.route("/api/login", methods=["POST"])
def api_login():
    data = request.get_json()
    username = data.get("username", "")
    password  = data.get("password", "")
    hashed    = hashlib.sha256(password.encode()).hexdigest()
    if USERS.get(username) == hashed:
        session["user"] = username
        log_event(username, "LOGIN")
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": "Invalid credentials"}), 401

@app.route("/api/logout", methods=["POST"])
def api_logout():
    user = session.pop("user", "unknown")
    log_event(user, "LOGOUT")
    return jsonify({"ok": True})

@app.route("/dashboard")
@login_required
def dashboard():
    return render_template("dashboard.html", user=session["user"])

# ─── STATUS ─────────────────────────────────────────────────────────────────
@app.route("/api/status")
@login_required
def api_status():
    return jsonify({**system_state})

# ─── COMMANDS ────────────────────────────────────────────────────────────────
def do_command(cmd_str, action_label):
    user = session.get("user", "unknown")
    resp = send_arduino(cmd_str)
    if resp["ok"]:
        d = resp["data"]
        system_state.update({k: d[k] for k in ("alarm","locked","voltage","tamper") if k in d})
        log_event(user, action_label, "OK")
        return jsonify({"ok": True, "state": system_state})
    else:
        log_event(user, action_label, f"FAIL: {resp['error']}")
        return jsonify({"ok": False, "error": resp["error"]}), 502

@app.route("/api/lock", methods=["POST"])
@login_required
def api_lock():
    return do_command("LOCK", "LOCK")

@app.route("/api/unlock", methods=["POST"])
@login_required
def api_unlock():
    return do_command("UNLOCK", "UNLOCK")

@app.route("/api/alarm/on", methods=["POST"])
@login_required
def api_alarm_on():
    return do_command("ALARM_ON", "ALARM ON")

@app.route("/api/alarm/off", methods=["POST"])
@login_required
def api_alarm_off():
    return do_command("ALARM_OFF", "ALARM OFF")

@app.route("/api/voltage")
@login_required
def api_voltage():
    resp = send_arduino("VOLTAGE")
    if resp["ok"]:
        v = resp["data"].get("voltage", system_state["voltage"])
        system_state["voltage"] = v
        return jsonify({"ok": True, "voltage": v})
    return jsonify({"ok": False, "error": resp["error"]}), 502

# ─── HISTORY ─────────────────────────────────────────────────────────────────
@app.route("/api/history")
@login_required
def api_history():
    limit = int(request.args.get("limit", 50))
    return jsonify(event_log[:limit])

# ─── SIMULATE (for testing without Arduino) ──────────────────────────────────
@app.route("/api/simulate", methods=["POST"])
@login_required
def api_simulate():
    """Toggle simulated values without a real Arduino."""
    d = request.get_json()
    for k in ("alarm","locked","tamper"):
        if k in d:
            system_state[k] = bool(d[k])
    if "voltage" in d:
        system_state["voltage"] = float(d["voltage"])
    system_state["online"] = True
    system_state["last_seen"] = datetime.now().strftime("%H:%M:%S")
    return jsonify({"ok": True, "state": system_state})

# ─── MAIN ─────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    t = threading.Thread(target=poll_status, daemon=True)
    t.start()
    app.run(host="0.0.0.0", port=5000, debug=True, use_reloader=False)