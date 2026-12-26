"""Time whole requests through Desk, and count screenshots that were returned too early.

usage: e2e.py base|new [samples] [scenario,...]
"""
import io
import json
import os
import subprocess
import sys
import time

import numpy as np
from PIL import Image

assert os.environ.get("XDG_RUNTIME_DIR") == "/tmp/pilot-t/run", "not the test desktop"
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, sys.argv[1]))
from desk import Desk

N = int(sys.argv[2]) if len(sys.argv) > 2 else 20
LOG = os.path.join(here, "events")


def events(since=0):
    with open(LOG) as f:
        return [e for e in map(json.loads, f) if e["t"] >= since]


app = subprocess.Popen(["/usr/bin/python3", os.path.join(here, "target.py"), LOG])
time.sleep(1.5)
desk = Desk()
desk.ask([])


def hardware():
    with open("/proc/interrupts") as f:
        return sum(int(n) for l in f if "i8042" in l or "SYNA" in l for n in l.split()[1:] if n.isdigit())


def pixels(jpeg):
    return np.asarray(Image.open(io.BytesIO(jpeg)).convert("L"), np.int16)


def run(name, make, check_stale=True):
    if len(sys.argv) > 3 and name not in sys.argv[3].split(","):
        return
    total, sent, stale, stopped, real = [], [], 0, 0, 0
    for i in range(N):
        time.sleep(0.25)
        actions = make(i)
        keys = hardware()
        start = time.monotonic()
        problem, jpeg = desk.ask(actions)
        end = time.monotonic()
        if problem:
            stopped += 1
            real += hardware() != keys
            time.sleep(2)
            continue
        total.append((end - start) * 1000)
        got = [e for e in events(start) if e["kind"] in ("press", "key", "scroll")]
        if got:
            sent.append((got[-1]["t"] - start) * 1000)
        if check_stale and actions:
            time.sleep(0.8)
            later = desk.ask([])[1]
            stale += float((abs(pixels(jpeg) - pixels(later)) > 40).mean()) > 0.0003
    line = lambda v: f"{np.median(v):7.1f} {min(v):7.1f} {max(v):7.1f} n={len(v)}" if v else "-"
    print(f"{name:12} total {line(total)} | delivered {line(sent)} | stale {stale} stopped {stopped} (real input during {real})", flush=True)


try:
    print("ready", [e for e in events() if e["kind"] in ("ready", "active")])
    spot = lambda i: (str(300 + i * 37 % 1200), str(300 + i * 53 % 600))
    run("look", lambda i: [])
    run("move", lambda i: [["move", *spot(i)]])
    run("click", lambda i: [["click", *spot(i)]])
    run("key", lambda i: [["key", "a"]])
    run("type40", lambda i: [["type", "the quick brown fox jumps over a lazy dg"]])
    run("scroll3", lambda i: [["scroll", "3"]])
    run("slow_app", lambda i: [["key", "F5"]])
    run("menu", lambda i: [["click", *spot(i), "right"]])
finally:
    desk.stop()
    app.kill()
