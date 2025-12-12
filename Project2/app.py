# app.py
import threading
import socket
import time
import os
import cv2
from flask import Flask, render_template, request, jsonify

import alarm as alarm_module      # NEW alarm engine (pygame-based)
from detector import ActivityDetector
import twilio_alert

app = Flask(__name__, template_folder="templates")

# ===============================
# DEFAULT SETTINGS
# ===============================
settings = {
    "wait_seconds": 30,
    "freeze_seconds": 8,
    "consecutive_threshold": 6,
    "sound_file": "sounds/beep.mp3",
    "twilio_sid": "",
    "twilio_token": "",
    "from_number": "",
    "to_number": "",
    "location_text": "Unknown",
    "camera_index": 0,
    "process_interval_ms": 10,
    "monitoring": False
}

# GLOBALS
camera = None
monitor_thread = None
_stop_flag = False
_alert_sent = False

# Create detector
_detector = ActivityDetector(
    freeze_seconds=settings["freeze_seconds"],
    consecutive_threshold=settings["consecutive_threshold"]
)

# ===============================
# UTILITY FUNCTIONS
# ===============================
def find_free_port(start=8001, host='127.0.0.1'):
    p = start
    while p < 9000:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((host, p))
                return p
            except OSError:
                p += 1
    raise RuntimeError("No free port found")

def open_camera_safe(idx, retries=5, delay=0.3):
    """Reliable Windows camera open using CAP_DSHOW"""
    for attempt in range(retries):
        try:
            cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
            time.sleep(0.25)
            if cap.isOpened():
                print(f"[camera] Opened camera index {idx}")
                return cap
        except Exception as e:
            print("[camera] ERROR opening:", e)

        time.sleep(delay)

    print(f"[camera] Failed to open camera index {idx}")
    return None

# ===============================
# MONITOR LOOP
# ===============================
def monitor_loop():
    global camera, _stop_flag, _alert_sent, settings, _detector
    print("[monitor] Loop started")

    # Apply UI settings to detector
    _detector.set_freeze_threshold(settings["freeze_seconds"])
    _detector.set_consecutive_threshold(settings["consecutive_threshold"])

    cam_idx = settings["camera_index"]
    camera = open_camera_safe(cam_idx)
    if camera is None:
        print("[monitor] Camera unavailable. Stopping monitor.")
        settings["monitoring"] = False
        return

    timer_started = False
    timer_start = 0
    _alert_sent = False

    while not _stop_flag:
        # Dynamic settings
        _detector.set_freeze_threshold(settings["freeze_seconds"])
        _detector.set_consecutive_threshold(settings["consecutive_threshold"])
        wait_s = settings["wait_seconds"]
        process_interval = settings["process_interval_ms"] / 1000.0

        ret, frame = camera.read()
        if not ret:
            print("[camera] Frame read failed")
            time.sleep(0.05)
            continue

        try:
            suspicious, annotated, debug = _detector.analyze(frame)
        except Exception as e:
            print("[detector] Error:", e)
            continue

        # -------- SUSPICIOUS LOGIC --------
        if suspicious and not timer_started:
            timer_started = True
            timer_start = time.time()
            print("[monitor] Suspicious detected → countdown started")

        if not suspicious and timer_started:
            timer_started = False
            print("[monitor] Suspicious cleared → countdown reset")

        if timer_started:
            elapsed = time.time() - timer_start

            # Trigger alarm
            if elapsed >= wait_s and not alarm_module.is_alarm_active():
                print("[monitor] Countdown finished → starting alarm")
                alarm_module.start_alarm(settings["sound_file"])

            # After alarm finish → send SMS + Call
            if not alarm_module.is_alarm_active() and timer_started and not _alert_sent:
                if alarm_module.ran_to_completion_and_clear():
                    print("[monitor] Alarm completed → Sending SMS + Call")
                    sid = settings["twilio_sid"]
                    tok = settings["twilio_token"]
                    frm = settings["from_number"]
                    to = settings["to_number"]
                    loc = settings["location_text"]

                    if sid and tok and frm and to:
                        twilio_alert.send_sms(sid, tok, frm, to, loc)
                        twilio_alert.make_call(sid, tok, frm, to)
                    else:
                        print("[monitor] Twilio not configured. Skipping.")

                    _alert_sent = True
                else:
                    print("[monitor] Alarm stopped manually → No SMS/Call")
                    _alert_sent = True

        # Show frame
        cv2.imshow("AI Safety Camera - Flask", annotated)
        if cv2.waitKey(1) & 0xFF == ord('q'):
            print("[monitor] 'q' pressed → stopping loop")
            break

        time.sleep(process_interval)

    # Cleanup
    if camera and camera.isOpened():
        camera.release()
    cv2.destroyAllWindows()

    settings["monitoring"] = False
    print("[monitor] Loop ended")

# ===============================
# ROUTES
# ===============================
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/status")
def status():
    return jsonify({
        "monitoring": settings["monitoring"],
        "alarm_active": alarm_module.is_alarm_active(),
    })

@app.route("/start", methods=["POST"])
def start():
    global monitor_thread, _stop_flag, _alert_sent

    data = request.json or {}

    # Required field
    to_num = (data.get("to_number") or "").strip()
    if not to_num:
        return "ERROR: Recipient number required", 400

    # Update settings
    settings["freeze_seconds"] = float(data.get("freeze_seconds", settings["freeze_seconds"]))
    settings["wait_seconds"] = int(data.get("wait_seconds", settings["wait_seconds"]))
    settings["consecutive_threshold"] = int(data.get("consecutive_threshold", settings["consecutive_threshold"]))
    settings["sound_file"] = data.get("sound_file", settings["sound_file"])
    settings["twilio_sid"] = data.get("twilio_sid", "")
    settings["twilio_token"] = data.get("twilio_token", "")
    settings["from_number"] = data.get("from_number", "")
    settings["to_number"] = to_num
    settings["location_text"] = data.get("location_text", "Unknown")
    settings["camera_index"] = int(data.get("camera_index", 0))
    settings["process_interval_ms"] = int(data.get("process_interval_ms", 10))

    # Apply to detector
    _detector.set_freeze_threshold(settings["freeze_seconds"])
    _detector.set_consecutive_threshold(settings["consecutive_threshold"])

    _stop_flag = False
    _alert_sent = False

    if not settings["monitoring"]:
        settings["monitoring"] = True
        monitor_thread = threading.Thread(target=monitor_loop, daemon=True)
        monitor_thread.start()
        return jsonify({"status": "Monitoring started"})
    else:
        return jsonify({"status": "Already running"})

@app.route("/stop", methods=["POST"])
def stop():
    global _stop_flag
    _stop_flag = True
    alarm_module.stop_alarm()
    return jsonify({"status": "Monitoring stopped"})

@app.route("/stop-alarm", methods=["POST"])
def stop_alarm():
    alarm_module.stop_alarm()
    return jsonify({"status": "Alarm stopped immediately"})

@app.route("/test-alarm", methods=["POST"])
def test_alarm():
    alarm_module.start_alarm(settings["sound_file"])
    return jsonify({"status": "Test alarm started"})

# ===============================
# MAIN
# ===============================
if __name__ == "__main__":
    if not os.path.isdir("sounds"):
        print("ERROR: Create sounds/ folder with mp3 files.")
    port = find_free_port(8001)
    print(f"Starting Flask at http://127.0.0.1:{port}")
    app.run(host="127.0.0.1", port=port, debug=False, threaded=True)
