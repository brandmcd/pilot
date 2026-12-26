"""Talking over Pilot, through a private loopback: the speaker feeds the microphone at full volume."""
import subprocess
import sys
import threading
import time

import numpy as np

import loop

sys.path[:0] = [a for a in sys.argv[1:] if a.startswith("/")]  # other versions of ears.py and voice.py
from common import plain
from ears import Ears
from voice import Voice

STOP = {"stop", "stop it", "stop that", "stop stop"}
LONG = ("I opened the browser and searched for the weather. It looks cloudy this afternoon, with light rain "
        "after five, so you may want to take a jacket when you leave.")
SHORT = ["Done.", "I opened the calculator for you.", "The settings window is open, and night light is on.",
         "I could not find that app, so nothing was changed.", "Click Allow if you want me to go ahead.", LONG]
USER = ["bench/clips/stop", "bench/clips/stop", "bench/clips/stop", "bench/clips/stop", "bench/clips/stop",
        "bench/clips/stop", "bench/clips/s1", "bench/clips/s2", "test/c2"]


class App:
    """What pilot.py does with speech, without the rest of Pilot."""
    settings, busy = {}, False

    def __init__(self):
        self.state = threading.RLock()
        self.voice = Voice(self)
        self.answered, self.hushed = [], []
        kill = self.voice.hush

        def hush():
            if self.voice.p and self.voice.p.poll() is None:
                self.hushed.append(time.monotonic())
            kill()
        self.voice.hush = hush

    def level(self, value): pass
    def show(self, *a): pass
    def halt(self): pass
    def speech_began(self): pass

    def hearing(self, words):
        if not self.voice.echo(words) and (len(plain(words).split()) > 1 or plain(words) in STOP):
            self.voice.hush()

    def heard(self, words):
        if "trace" in sys.argv:
            print(f"   phrase {words!r} during={getattr(self.voice, 'during', None)} barged={getattr(self.voice, 'barged', None)}")
        if not self.voice.echo(words) and plain(words):
            self.voice.hush()
            self.answered.append(words)


loop.start()
app = App()
trace = []
if "trace" in sys.argv and hasattr(app.voice, "clean"):
    clean = app.voice.clean

    def spy(block):
        out = clean(block)
        trace.append("U" if out[1] and out[2] else "?" if out[2] is None else "." if out[1] else " ")
        if app.voice.fresh is False and app.voice.ref is not None and app.voice.shift is None:
            trace[-1] = "a"
        return out

    app.voice.clean = spy
    speak = app.voice.hush

    def mark():
        if app.voice.p and app.voice.p.poll() is None:
            trace.append("|HUSH|")
        speak()

    app.voice.hush = mark
ears = Ears(app)
ears.load()
app.voice.load()
ears.switch(True)
time.sleep(1.5)


def finish():
    time.sleep(0.3)
    while app.voice.lock.locked():
        time.sleep(0.05)
    time.sleep(2)


if "alone" in sys.argv:
    mine, cut = 0, 0
    for words in SHORT:
        app.answered.clear()
        app.hushed.clear()
        app.voice.say(words)
        finish()
        mine += bool(app.answered)
        cut += bool(app.hushed)
        print("alone:", "answered itself " + str(app.answered) if app.answered else "ok", "cut itself off" if app.hushed else "", flush=True)
    print(f"answered itself {mine}/{len(SHORT)}, cut itself off {cut}/{len(SHORT)}")
else:
    hushes, stops, early = [], [], 0
    for n, clip in enumerate(USER):
        app.hushed.clear()
        app.voice.say(LONG)
        time.sleep(2 + 0.17 * n)
        app.answered.clear()
        early += len(app.hushed)
        trace.append("|USER|")
        app.hushed.clear()
        begin = time.monotonic()
        subprocess.run(["pw-play", "-P", "node.dont-fallback=true", "--target", loop.SINK, clip + ".wav"], timeout=15)
        time.sleep(1.8)
        app.voice.hush()
        time.sleep(1.5)
        took = app.hushed[0] - begin - 0.13 if app.hushed else None  # 0.13 s: a new player's usual delay
        hushes.append(took)
        if trace:
            print("  ", "".join(trace).strip())
            trace.clear()
        if "stop" in clip:
            stops.append(any(plain(w) in STOP for w in app.answered))
        print(f"{clip}: hushed after {took if took is None else round(took, 2)} s, took it as {app.answered}", flush=True)
    done = [h for h in hushes if h is not None and h < 2]
    print(f"hushed {len(done)}/{len(hushes)}, median {np.median(done) if done else float('nan'):.2f} s; "
          f"stop recognised {sum(stops)}/{len(stops)}; cut itself off before the user spoke {early}")
ears.switch(False)
time.sleep(0.5)
