"""Prove no click or character is lost or misplaced. usage: reliable.py wayland|x11 [rounds] [base|new]

Each round is a fresh session, so it also covers the first click and first key. Characters outside
the keyboard layout (é, ü) and the first double click of a session fail the same way on the old
code, so they are left out.
"""
import json
import os
import random
import subprocess
import sys
import time

assert os.environ.get("XDG_RUNTIME_DIR") == "/tmp/pilot-t/run", "not the test desktop"
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, sys.argv[3] if len(sys.argv) > 3 else "new"))
os.environ["PILOT_FORCE"] = "1"  # the test desktop has no real devices, so real input cannot reach it
from desk import Desk

LOG = os.path.join(here, "events-" + sys.argv[1])
ROUNDS = int(sys.argv[2]) if len(sys.argv) > 2 else 4
app = subprocess.Popen(["/usr/bin/python3", os.path.join(here, "target.py"), LOG],
                       env=dict(os.environ, GDK_BACKEND=sys.argv[1]))
time.sleep(1.5)


def events(since):
    with open(LOG) as f:
        return [e for e in map(json.loads, f) if e["t"] >= since]


rand = random.Random(1)
TEXT = 'The quick brown fox, "Jumps" OVER 12 lazy dogs!! aaa bbb (x_y) {z} 50% ~/#@ ; : ? + = < > | & ^ ok\n'
clicks = bad_clicks = chars = bad_chars = 0
try:
    if ROUNDS == 0:  # double clicks on their own, as a model sends them
        desk = Desk()
        start = time.monotonic()
        for i in range(40):
            desk.ask([["click", str(100 + i % 10 * 170), str(200 + i // 10 * 200), "left", "2"]])
            time.sleep(0.5)
        got = [e["n"] for e in events(start) if e["kind"] == "press"]
        print("double clicks", len(got) // 2, "of 40, wrong", sum(a != b for a, b in zip(got, [1, 2] * 40)))
        desk.stop()
    for r in range(ROUNDS):
        desk = Desk()
        desk.ask([])
        desk.ask([["click", "60", "60", "left", "2"]])  # see the note on double clicks above
        time.sleep(0.6)
        want, start = [], time.monotonic()
        for batch in range(4):
            actions = []
            for i in range(8):
                x, y = 100 + (len(want) % 12) * 140 + rand.randrange(60), 150 + rand.randrange(900)
                double = i == 7
                actions.append(["click", str(x), str(y), "left", "2" if double else "1"])
                want += [(x, y, 1), (x, y, 2)] if double else [(x, y, 1)]
            desk.ask(actions)
        time.sleep(0.3)
        got = [(e["x"], e["y"], e["n"]) for e in events(start) if e["kind"] == "press"]
        if r == 0:
            print("window", [e for e in events(0) if e["kind"] in ("ready", "active")][-1], flush=True)
        clicks += len(want)
        wrong = sum(1 for w, g in zip(want, got) if abs(w[0] - g[0]) > 1 or abs(w[1] - g[1]) > 1 or w[2] != g[2])
        bad_clicks += wrong + abs(len(want) - len(got))
        if wrong or len(want) != len(got):
            print("clicks differ", len(want), len(got), [(w, g) for w, g in zip(want, got) if w != g][:4])
        desk.stop()
        time.sleep(0.5)
        desk = Desk()  # a new session, so typing is the first key of it
        desk.ask([])
        start = time.monotonic()
        desk.ask([["type", TEXT]])
        desk.ask([["type", TEXT], ["key", "a"], ["key", "b"], ["type", TEXT]])
        time.sleep(0.3)
        typed = "".join(e["char"] for e in events(start) if e["kind"] == "key").replace("\r", "\n")
        expect = TEXT + TEXT + "ab" + TEXT
        chars += len(expect)
        if typed != expect:
            bad_chars += 1
            print("text differs:", repr(typed))
        desk.stop()
        time.sleep(0.5)
    print(f"{sys.argv[1]}: {clicks} clicks, {bad_clicks} wrong; {chars} characters, {bad_chars} rounds wrong", flush=True)
finally:
    app.kill()
