"""Time from say() to the first sound out of a private virtual speaker, and any silent gaps within a reply."""
import subprocess
import sys
import threading
import time

import numpy as np

import loop

sys.path[:0] = sys.argv[1:]  # a folder with other versions of voice.py, to compare
from ears import Ears
from voice import Voice

REPLIES = ["Done.", "I opened the calculator for you.", "Opened it, and the page is loading now.",
           "The calculator is open now.", "I could not find that app, so nothing was changed.",
           "Your next meeting is at three o'clock, in the Beyster building.",
           "Yes, the battery is at eighty percent. It should last until tonight.",
           "Click Allow if you want me to go ahead."]


class App:
    settings = {}


loop.start()
rec = subprocess.Popen(["pw-record", "-P", "node.dont-fallback=true", "--raw", "--rate", "16000", "--channels", "1", "--format", "s16", "--latency",
                        "40ms", "--target", loop.MIC, "-"], stdout=subprocess.PIPE)
got = []


def read():
    while data := rec.stdout.read(1024):
        got.append((time.monotonic(), np.frombuffer(data, np.int16)))


threading.Thread(target=read, daemon=True).start()
asr = Ears(App())
asr.load()
voice = Voice(App())
voice.load()
time.sleep(1)
first = []
for words in REPLIES:
    got.clear()
    start = time.monotonic()
    voice.say(words)
    time.sleep(0.2)
    while voice.lock.locked():
        time.sleep(0.05)
    time.sleep(0.5)
    sound = np.concatenate([a for _, a in got]).astype(int)
    loud = np.nonzero(np.abs(sound) > 500)[0]
    onset = got[0][0] - 512 / 16000 + loud[0] / 16000 - start
    gap = np.diff(loud).max() / 16000
    first.append(onset)
    print("   transcribed:", asr.words(sound.astype(np.float32) / 32768))
    print(f"first sound {onset:.2f} s, longest silence {gap:.2f} s, spoke {(loud[-1] - loud[0]) / 16000:.1f} s: {words}", flush=True)
rec.kill()
print(f"median {np.median(first):.2f} max {max(first):.2f}")
