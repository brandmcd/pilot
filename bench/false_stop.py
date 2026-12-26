"""Takeover check on while the screen redraws constantly: a stop with no real input is a false one."""
import os
import subprocess
import sys
import time

assert os.environ.get("XDG_RUNTIME_DIR") == "/tmp/pilot-t/run", "not the test desktop"
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "new"))
os.environ.pop("PILOT_FORCE", None)
from desk import Desk


def hardware():
    with open("/proc/interrupts") as f:
        return sum(int(n) for l in f if "i8042" in l or "SYNA" in l for n in l.split()[1:] if n.isdigit())


app = subprocess.Popen(["/usr/bin/python3", os.path.join(here, "target.py"), os.path.join(here, "events-f")])
time.sleep(1.5)
desk = Desk()
runs = real = false = 0
try:
    end = time.monotonic() + 55
    while time.monotonic() < end:
        time.sleep(1.6)  # longer than the daemon's recent input window
        keys = hardware()
        problem, _ = desk.ask([["click", "500", "500"], ["type", "the quick brown fox " * 5],
                               ["scroll", "5"], ["click", "900", "600"], ["key", "ctrl+a"]])
        runs += 1
        if problem:
            real, false = real + (hardware() != keys), false + (hardware() == keys)
    print(f"{runs} batches of 109 actions: {false} false stops, {real} stops during real input", flush=True)
finally:
    desk.stop()
    app.kill()
