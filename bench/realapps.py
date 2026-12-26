"""Real apps: time per action, and screenshots returned before the screen finished.

usage: realapps.py base|new editor|find|calc [rounds]
"""
import io
import os
import statistics
import subprocess
import sys
import time

from PIL import Image, ImageChops

assert os.environ.get("XDG_RUNTIME_DIR") == "/tmp/pilot-t/run", "not the test desktop"
here = os.path.dirname(os.path.abspath(__file__))
source = open(os.path.join(here, sys.argv[1], "daemon.py")).read().rsplit("serve()", 1)[0]
d = type(sys)("daemon")
exec(compile(source, "daemon.py", "exec"), d.__dict__)
d.Gst.init(None)
desk = d.Desktop()
old = not hasattr(desk, "jpeg")
canvas = None


def shot():
    """The reply's screenshot, assembled the way desk.py does it."""
    global canvas
    if not old:
        return Image.open(io.BytesIO(desk.jpeg()[0])).convert("L")
    parts, body, _ = desk.changes()
    canvas = canvas or Image.new("RGB", (desk.width, desk.height))
    for x, y, size in parts:
        canvas.paste(Image.open(io.BytesIO(body[:size])), (x, y))
        body = body[size:]
    out = io.BytesIO()
    canvas.save(out, "JPEG", quality=80)
    return Image.open(out).convert("L")


def differs(a, b):
    # ignore the top bar, where the clock is
    box = (0, 40, desk.width, desk.height)
    return sum(ImageChops.difference(a.crop(box), b.crop(box)).histogram()[50:]) > 600


times, stale = {}, {}


def act(name, *action):
    desk.pause(1.2)
    start = time.monotonic()
    desk.run([list(action)], True)
    got = shot()
    times.setdefault(name, []).append((time.monotonic() - start) * 1000)
    desk.pause(1.0)
    stale[name] = stale.get(name, 0) + differs(got, shot())


app = {"editor": ["gnome-text-editor", "--new-window"], "find": ["gnome-text-editor", "--new-window"], "calc": ["gnome-calculator"]}[sys.argv[2]]
proc = subprocess.Popen(app, stdout=-3, stderr=-3)
try:
    desk.pause(3)
    act("first click", "click", "960", "600")
    for i in range(int(sys.argv[3]) if len(sys.argv) > 3 else 4):
        if sys.argv[2] == "find":
            act("ctrl+f", "key", "ctrl+f")
            act("esc find", "key", "esc")
            continue
        if sys.argv[2] == "editor":
            act("type", "type", "hello world\n")
            act("ctrl+f", "key", "ctrl+f")
            act("esc find", "key", "esc")
            act("menu F10", "key", "F10")
            act("esc menu", "key", "esc")
        else:
            act("type", "type", "12*34=")
            act("esc", "key", "esc")
            act("click", "click", "960", "600")
        act("overview", "key", "super")
        act("overview off", "key", "super")
    for name, v in times.items():
        print(f"{name:13} {statistics.median(v):7.0f} {min(v):7.0f} {max(v):7.0f} n={len(v)} stale {stale[name]}")
    v = sum(times.values(), [])
    print(f"{'ALL':13} {statistics.median(v):7.0f} {min(v):7.0f} {max(v):7.0f} n={len(v)} stale {sum(stale.values())}", flush=True)
finally:
    proc.kill()
    desk.close()
