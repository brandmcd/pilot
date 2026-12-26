"""Time the parts of one request inside the daemon. usage: stages.py base|new [encode|input]"""
import io
import os
import subprocess
import sys
import time

import numpy as np
from PIL import Image

assert os.environ.get("XDG_RUNTIME_DIR") == "/tmp/pilot-t/run", "not the test desktop"
here = os.path.dirname(os.path.abspath(__file__))
source = open(os.path.join(here, sys.argv[1], "daemon.py")).read().rsplit("serve()", 1)[0]
d = type(sys)("daemon")
exec(compile(source, "daemon.py", "exec"), d.__dict__)


def timed(name, fn, n=30, before=None):
    v = []
    for _ in range(n):
        if before:
            before()
        start = time.monotonic()
        fn()
        v.append((time.monotonic() - start) * 1000)
    print(f"{name:26} {np.median(v):8.2f} {min(v):8.2f} {max(v):8.2f} n={n}")


app = subprocess.Popen(["/usr/bin/python3", os.path.join(here, "target.py"), os.path.join(here, "events")])
time.sleep(1.5)
d.Gst.init(None)
desk = d.Desktop()
try:
    desk.run([["click", "900", "500"]], True)
    desk.pause(0.3)
    if "encode" not in sys.argv:
        desk.pause(0.5)
        timed("lock check", lambda: d.call("org.gnome.ScreenSaver", "/org/gnome/ScreenSaver",
                                           "org.gnome.ScreenSaver", "GetActive"))
        timed("person_active", desk.person_active)
        timed("hardware_events", d.hardware_events)
        desk.run([["click", "900", "500"]], True)
        for name, action in (("move", ["move", "700", "500"]), ("click", ["click", "900", "500"]),
                             ("key", ["key", "a"]), ("type 40", ["type", "abcd efgh " * 4]),
                             ("scroll 3", ["scroll", "3"])):
            step, args = desk.parse(action)
            timed(f"input {name}", lambda: step(*args), 20, lambda: desk.pause(0.1))

        if "input" in sys.argv:
        raise SystemExit
    # input to the first new frame, and to the last one before 0.5 s of quiet
        for name, action in (("click", ["click", "600", "400"]), ("key", ["key", "b"]),
                             ("menu", ["click", "900", "500", "right"]), ("slow F5", ["key", "F5"])):
            first, last = [], []
            for i in range(20):
                if name == "menu":
                    desk.run([["click", "300", "300"]], True)
                desk.pause(0.4)
                step, args = desk.parse(action)
                start = desk.frame[1]
                step(*args)
                sent, seen = desk.last_input, []
                while time.monotonic() - sent < 0.7:
                    desk.pause(0.002)
                    if desk.frame[1] > start:
                        start = desk.frame[1]
                        seen.append((start - sent) * 1000)
                if seen:
                    first.append(seen[0])
                    last.append(seen[-1])
            for label, v in ((f"{name} first frame", first), (f"{name} last frame", last)):
                print(f"{label:26} {np.median(v):8.2f} {min(v):8.2f} {max(v):8.2f} n={len(v)}")

    if hasattr(d, "thin_only"):
        pixels = desk.frame[0]
        stride = len(pixels) // desk.height
        row = bytes(255 - c for c in pixels[:stride])
        big, thin = bytearray(pixels), bytearray(pixels)
        big[500 * stride:501 * stride] = bytes(255 - c for c in pixels[500 * stride:501 * stride])
        for y in range(desk.height):
            thin[y * stride + 400:y * stride + 408] = bytes(8)
        same, big, thin = bytes(bytearray(pixels)), bytes(big), bytes(thin)
        buf = d.Gst.Buffer.new_wrapped(pixels)
        timed("frame copy from GStreamer", lambda: buf.extract_dup(0, len(pixels)))
        timed("frame unchanged", lambda: pixels == same)
        timed("frame changed", lambda: (pixels == big, d.thin_only(pixels, big, stride)))
        timed("frame thin, full height", lambda: d.thin_only(pixels, thin, stride))

        def encode(width):
            desk.encoded = None
            desk.jpeg(width)

        timed("jpeg full", lambda: encode(None))
        timed("jpeg 1280 wide", lambda: encode(1280))
        timed("jpeg cached", desk.jpeg)
        print("jpeg bytes", len(desk.jpeg()[0]))
finally:
    desk.close()
    app.kill()
