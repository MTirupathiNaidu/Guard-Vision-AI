# alarm.py
"""
Non-blocking, stoppable alarm module using pygame.mixer.

Features:
- start_alarm(sound_path) -> starts a background thread that plays:
    5 rings, each ~5 seconds of sound (loops inside), with 3s gap between rings.
- stop_alarm() -> requests immediate stop, stops pygame playback right away.
- is_alarm_active() -> True while the alarm thread is running.
- ran_to_completion_and_clear() -> returns True if alarm ran fully (all rings)
    since last check; clears the flag on read.
"""

import threading
import time
import os
import pygame

_alarm_thread = None
_alarm_lock = threading.Lock()
_alarm_active = False
_stop_flag = False
_ran_to_completion = False

# Initialize pygame mixer once
def _ensure_mixer_initialized():
    if not pygame.mixer.get_init():
        # Try to initialize with reasonable defaults
        pygame.mixer.init(frequency=22050, size=-16, channels=2, buffer=4096)

def _play_segment(sound_path, duration_sec):
    """
    Play the given sound_path in loop mode for up to duration_sec seconds,
    but return early if _stop_flag is set. Uses pygame.mixer.music.
    Note: pygame.mixer.music supports streaming large files and mp3.
    """
    global _stop_flag
    try:
        # Load and play
        pygame.mixer.music.load(sound_path)
        pygame.mixer.music.play(-1)  # loop indefinitely
    except Exception as e:
        # If load/play fails, abort early
        print("[alarm] pygame play error:", e)
        return

    start = time.time()
    # check stop flag frequently
    while (time.time() - start) < duration_sec:
        if _stop_flag:
            break
        # sleep small interval to remain responsive
        time.sleep(0.08)

    # stop the music for this segment
    try:
        pygame.mixer.music.stop()
    except Exception:
        pass

def _alarm_worker(sound_path):
    """
    Worker thread that enforces:
      - 5 rings
      - each ring: play for 5.0 seconds (looping sound if file is short)
      - gap between rings: 3.0 seconds
    Checks _stop_flag frequently so it can stop quickly.
    """
    global _alarm_active, _stop_flag, _ran_to_completion
    with _alarm_lock:
        _alarm_active = True
        _stop_flag = False
        _ran_to_completion = False

    try:
        # Ensure mixer ready
        try:
            _ensure_mixer_initialized()
        except Exception as e:
            print("[alarm] mixer init error:", e)

        rings = 5
        for i in range(rings):
            if _stop_flag:
                break
            # Play segment (responsive)
            _play_segment(sound_path, 5.0)  # 5 seconds of play (with early stop)
            if _stop_flag:
                break
            # Gap 3 seconds (check stop flag during gap)
            gap_start = time.time()
            while (time.time() - gap_start) < 3.0:
                if _stop_flag:
                    break
                time.sleep(0.08)
            if _stop_flag:
                break

        # If we exited the loop without stop request, mark ran to completion
        if not _stop_flag:
            _ran_to_completion = True
    finally:
        # Ensure music is stopped
        try:
            pygame.mixer.music.stop()
        except Exception:
            pass
        with _alarm_lock:
            _alarm_active = False
            # Do NOT clear _ran_to_completion here - caller reads it
            _stop_flag = False

def start_alarm(sound_path):
    """
    Start alarm pattern in background thread.
    Returns True if started, False otherwise (e.g. already active or file missing).
    """
    global _alarm_thread, _alarm_active, _stop_flag, _ran_to_completion

    if _alarm_active:
        print("[alarm] already active")
        return False

    if not os.path.exists(sound_path):
        print("[alarm] sound file not found:", sound_path)
        return False

    # Initialize pygame mixer (safe to call repeatedly)
    try:
        _ensure_mixer_initialized()
    except Exception as e:
        print("[alarm] failed to init mixer:", e)

    with _alarm_lock:
        _stop_flag = False
        _ran_to_completion = False

    _alarm_thread = threading.Thread(target=_alarm_worker, args=(sound_path,), daemon=True)
    _alarm_thread.start()
    return True

def stop_alarm():
    """Request immediate stop. Returns immediately. Playback will stop quickly."""
    global _stop_flag
    with _alarm_lock:
        _stop_flag = True
    # Also ensure pygame music stopped (defensive)
    try:
        pygame.mixer.music.stop()
    except Exception:
        pass
    return True

def is_alarm_active():
    return _alarm_active

def ran_to_completion_and_clear():
    """
    Return True if the alarm completed all rings without being stopped since
    the last call to this function. Clears the flag on read.
    """
    global _ran_to_completion
    val = _ran_to_completion
    _ran_to_completion = False
    return val
