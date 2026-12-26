"""JPEG encoders fed the capture's own BGRx pixels, on a screenshot of the test desktop."""
import io
import time

import cv2
import gi
import numpy as np
from PIL import Image

gi.require_version("Gst", "1.0")
from gi.repository import Gst

Gst.init(None)
# A busy, repeatable screen: gradient, noise and text.
a = np.zeros((1200, 1920, 4), np.uint8)
a[..., :3] = (np.linspace(20, 230, 1920, dtype=np.uint8))[None, :, None]
a[100:500, 100:900, :3] = np.random.default_rng(0).integers(0, 255, (400, 800, 3))
for i in range(30):
    cv2.putText(a, "the quick brown fox jumps over the lazy dog " * 2, (950, 40 + i * 38), 0, 0.8, (0, 0, 0, 0), 1)
raw = a.tobytes()


def timed(name, fn, n=30):
    v = []
    for _ in range(n):
        time.sleep(0.05)
        start = time.monotonic()
        out = fn()
        v.append((time.monotonic() - start) * 1000)
    print(f"{name:26} {np.median(v):8.2f} {min(v):8.2f} {max(v):8.2f} n={n} {len(out)} bytes")


view = np.frombuffer(raw, np.uint8).reshape(1200, 1920, 4)
Q = [cv2.IMWRITE_JPEG_QUALITY, 80]
timed("cv2 BGRx", lambda: cv2.imencode(".jpg", view, Q)[1].tobytes())
timed("cv2 BGRx to 1280x800", lambda: cv2.imencode(".jpg", cv2.resize(view, (1280, 800), interpolation=cv2.INTER_AREA), Q)[1].tobytes())


def pil():
    out = io.BytesIO()
    Image.frombuffer("RGB", (1920, 1200), raw, "raw", "BGRX", 0, 1).save(out, "JPEG", quality=80)
    return out.getvalue()


timed("PIL BGRX", pil)
pipe = Gst.parse_launch("appsrc name=in caps=video/x-raw,format=BGRx,width=1920,height=1200,framerate=0/1 "
                        "! jpegenc quality=80 ! appsink name=out sync=false")
pipe.set_state(Gst.State.PLAYING)


def gst():
    pipe.get_by_name("in").emit("push-buffer", Gst.Buffer.new_wrapped(raw))
    b = pipe.get_by_name("out").emit("pull-sample").get_buffer()
    return b.extract_dup(0, b.get_size())


timed("gst jpegenc BGRx", gst)
pipe.set_state(Gst.State.NULL)
start = time.monotonic()
import subprocess
for mod in ("cv2", "numpy", "PIL.Image"):
    v = []
    for _ in range(5):
        s = time.monotonic()
        subprocess.run(["/usr/bin/python3", "-c", "import " + mod], check=True)
        v.append((time.monotonic() - s) * 1000)
    print(f"{'python -c import ' + mod:26} {np.median(v):8.1f} {min(v):8.1f} {max(v):8.1f} n=5")
