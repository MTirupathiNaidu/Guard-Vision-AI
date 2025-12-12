# detector.py
import time
import mediapipe as mp
import cv2

mp_pose = mp.solutions.pose

class ActivityDetector:
    def __init__(self, freeze_seconds=8, consecutive_threshold=6, movement_threshold=0.0028):
        """
        freeze_seconds: how long of no-movement to consider freeze (seconds)
        consecutive_threshold: number of consecutive "suspicious frames" to confirm (debounce)
        movement_threshold: minimal nose-y change to count as movement
        """
        self.pose = mp_pose.Pose(min_detection_confidence=0.5, min_tracking_confidence=0.5)
        self.freeze_seconds_required = float(freeze_seconds)
        self.suspicious_threshold = int(consecutive_threshold)
        self.movement_threshold = float(movement_threshold)

        # state
        self.prev_nose_y = None
        self.last_movement_time = time.time()
        self.suspicious_count = 0
        self.max_count = 120
        self.freeze_seconds_current = 0.0

    def set_freeze_threshold(self, sec):
        try:
            self.freeze_seconds_required = float(sec)
        except:
            pass

    def set_consecutive_threshold(self, n):
        try:
            self.suspicious_threshold = int(n)
        except:
            pass

    def analyze(self, frame):
        """
        Input: BGR frame
        Returns:
            suspicious_confirmed (bool),
            annotated_frame,
            debug_info (dict)
        """
        frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        result = self.pose.process(frame_rgb)

        if not result.pose_landmarks:
            # No person found -> decay suspicious counter and reset freeze timer
            self.suspicious_count = max(0, self.suspicious_count - 1)
            self.freeze_seconds_current = 0.0
            annotated = frame.copy()
            cv2.putText(annotated, "Status: NO PERSON", (10,30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (200,200,0), 2)
            return False, annotated, {"reason": "no_person", "count": self.suspicious_count, "freeze": self.freeze_seconds_current}

        kp = result.pose_landmarks.landmark
        try:
            nose = kp[mp_pose.PoseLandmark.NOSE]
            left_hip = kp[mp_pose.PoseLandmark.LEFT_HIP]
            right_hip = kp[mp_pose.PoseLandmark.RIGHT_HIP]
        except Exception:
            self.suspicious_count = max(0, self.suspicious_count - 1)
            annotated = frame.copy()
            return False, annotated, {"reason": "landmark_error", "count": self.suspicious_count}

        current_nose_y = nose.y

        if self.prev_nose_y is None:
            self.prev_nose_y = current_nose_y

        movement = abs(current_nose_y - self.prev_nose_y)

        # Movement logic: if movement above threshold -> update last_movement_time
        if movement > self.movement_threshold:
            self.last_movement_time = time.time()

        # Update prev value
        self.prev_nose_y = current_nose_y

        # Compute freeze time since last movement
        self.freeze_seconds_current = round(time.time() - self.last_movement_time, 2)

        # Determine instantaneous suspect (freeze or fall)
        freeze_detected = self.freeze_seconds_current >= self.freeze_seconds_required
        fall_detected = (left_hip.y > 0.75) and (right_hip.y > 0.75)

        suspect_now = freeze_detected or fall_detected

        # Debounce: maintain suspicious_count
        if suspect_now:
            self.suspicious_count = min(self.max_count, self.suspicious_count + 1)
        else:
            # quick decay when movement resumes
            self.suspicious_count = max(0, self.suspicious_count - 2)

        suspicious_confirmed = self.suspicious_count >= self.suspicious_threshold

        # Annotate frame: draw landmarks and text
        annotated = frame.copy()
        h, w, _ = frame.shape
        for lm in result.pose_landmarks.landmark:
            cx, cy = int(lm.x * w), int(lm.y * h)
            cv2.circle(annotated, (cx, cy), 2, (0,255,0), -1)

        # Freeze timer display
        cv2.putText(annotated,
                    f"Freeze: {self.freeze_seconds_current}s / {self.freeze_seconds_required}s",
                    (10,30), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                    (0,0,255) if suspicious_confirmed else (0,255,0), 2)

        status_text = "SUSPICIOUS" if suspicious_confirmed else ("FALL" if fall_detected else "NORMAL")
        cv2.putText(annotated, f"Status: {status_text} (c={self.suspicious_count})", (10,70),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                    (0,0,255) if suspicious_confirmed else (0,255,0), 2)

        debug = {
            "freeze_seconds": self.freeze_seconds_current,
            "freeze_detected": freeze_detected,
            "fall_detected": fall_detected,
            "movement": movement,
            "count": self.suspicious_count,
            "threshold": self.suspicious_threshold
        }

        return suspicious_confirmed, annotated, debug
