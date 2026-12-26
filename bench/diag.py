import os, subprocess, sys, time
from PIL import Image, ImageChops
assert os.environ.get("XDG_RUNTIME_DIR") == "/tmp/pilot-t/run"
here = os.path.dirname(os.path.abspath(__file__))
d = type(sys)("daemon")
exec(compile(open(os.path.join(here, "new/daemon.py")).read().rsplit("serve()", 1)[0], "daemon.py", "exec"), d.__dict__)
d.Gst.init(None)
desk = d.Desktop()
frames = []
desk.pipe.get_by_name("out").connect("new-sample", lambda *a: frames.append(desk.frame) or d.Gst.FlowReturn.OK)
image = lambda p: Image.frombuffer("RGB", (1920, 1200), p, "raw", "BGRX", 0, 1)
proc = subprocess.Popen(["gnome-text-editor", "--new-window"], stdout=-3, stderr=-3)
desk.pause(3)
for action in (["click", "960", "600"], ["type", "hello world\n"], ["key", "ctrl+f"], ["key", "esc"]):
    desk.pause(1.2)
    frames.clear()
    last, t = desk.frame[0], time.monotonic()
    for step, args in [desk.parse(action)]:
        step(*args)
    desk.pause(1.3)
    out, seen = [], None
    for p, when, caps in list(frames):
        if p is last: continue
        box = ImageChops.difference(image(p), image(last)).getbbox()
        if box: out.append(f"{(when - t) * 1000:.0f}{'' if when != seen else '*'}:{box[0]},{box[1]},{box[2]-box[0]}x{box[3]-box[1]}")
        last, seen = p, when
    print(action, len(out), " ".join(out[:14]), "...", " ".join(out[-14:]), flush=True)
proc.kill(); desk.close()
