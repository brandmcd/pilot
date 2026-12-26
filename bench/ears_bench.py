"""Time from the end of speech to the final transcript. Clips are fed to Ears.listen at real speed."""
import os
import sys
import threading
import time
import wave

import numpy as np

from ears import Ears
from voice import Voice

CLIPS = sys.argv[1:] or ["test/c1", "test/c2", "test/c3", "test/c4", "bench/clips/s1", "bench/clips/s2",
                         "bench/clips/p1", "bench/clips/p2", "bench/clips/p3", "bench/clips/p4", "bench/clips/stop"]


class App:
    settings, busy = {}, False

    def __init__(self):
        self.state = threading.RLock()
        self.began, self.early_, self.final = [], [], []
        self.voice = Voice(self)

    def level(self, value): pass
    def show(self, *a): pass
    def halt(self): pass
    def hearing(self, words): pass
    def speech_began(self): self.began.append(time.monotonic())
    def early(self, words): self.early_.append((time.monotonic(), words))
    def heard(self, words): self.final.append((time.monotonic(), words))


class Feed:
    def __init__(self):
        r, w = os.pipe()
        self.stdout, self.w = os.fdopen(r, "rb", 0), w

    def poll(self): return None


app = App()
ears = Ears(app)
ears.load()
ears.words(np.zeros(16000, np.float32))
lat, early = [], []
for name in CLIPS:
    a = np.frombuffer(wave.open(name + ".wav").readframes(10**7), np.int16)
    last = np.nonzero(np.abs(a.astype(int)) > 300)[0][-1]
    data = np.concatenate([np.zeros(16000, np.int16), a, np.zeros(32000, np.int16)])
    end = 16000 + last
    app.__init__()
    feed, ended = Feed(), []

    def play():
        t = time.monotonic()
        for i in range(0, len(data) - 511, 512):
            time.sleep(max(0, t + (i + 512) / 16000 - time.monotonic()))
            os.write(feed.w, data[i:i + 512].tobytes())
            if i <= end < i + 512:
                ended.append(time.monotonic())
        os.close(feed.w)

    threading.Thread(target=play, daemon=True).start()
    ears.listen(feed, ears.generation)
    time.sleep(0.5)
    done = ended[0]
    took = app.final[-1][0] - done if app.final else float("nan")
    first = next((t - done for t, _ in app.early_ if t > done), float("nan"))
    lat.append(took)
    early.append(first)
    print(f"{name:16} phrases {len(app.final)} final {took:.2f} early {first:.2f} (early calls {len(app.early_)})",
          [w for _, w in app.final], flush=True)
print(f"final: median {np.nanmedian(lat):.2f} max {np.nanmax(lat):.2f}  early median {np.nanmedian(early) if any(e == e for e in early) else float('nan'):.2f}")
