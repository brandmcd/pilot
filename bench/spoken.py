"""Time spoken instructions end to end in the test desktop: end of speech to first change on screen, and to done.

usage: spoken.py APP_FOLDER CLIP... (after `t start` of that app; run on the laptop inside /tmp/pilot-t)
"""
import json, os, subprocess, sys, threading, time, wave
import numpy as np

app, clips = sys.argv[1], sys.argv[2:]
PY = os.path.expanduser("~/.local/share/pilot/venv/bin/python")
sys.path.insert(0, app)
from pilot import ask_app


def speech_end(path):
    w = wave.open(path)
    a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(float).reshape(-1, w.getnchannels())[:, 0]
    n = w.getframerate() // 100
    loud = [i for i in range(len(a) // n) if np.sqrt((a[i * n:(i + 1) * n] ** 2).mean()) > 300]
    return (loud[-1] + 1) / 100


for clip in clips:
    begin = time.monotonic()
    p = subprocess.Popen(["pw-play", "-P", "node.dont-fallback=true", "--target", "pilot_test", clip + ".wav"])
    end = begin + speech_end(clip + ".wav")
    size = os.path.getsize("app.log")
    seen = {}
    was = False
    while time.monotonic() < end + 20:
        s = ask_app({"command": "status"})
        now = time.monotonic() - end
        new = open("app.log", errors="replace").read()[size:]
        for mark, name in (("first tool", "first action"), ("done without", "first action"), ("act: ", "acted"),
                           ("finished", "answered"), ("voice began", "voice")):
            if mark in new:
                seen.setdefault(name, round(now, 2))
        if "answered" in seen and now > seen["answered"] + 2 and not s["busy"]:
            break
        time.sleep(0.03)
    p.wait()
    print(clip, json.dumps(seen), s["shown"][:60], flush=True)
