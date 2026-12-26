"""Scaled screenshots: the image has the asked size and its coordinates hit the right pixel."""
import io
import os
import subprocess
import sys
import time
import json

from PIL import Image

assert os.environ.get("XDG_RUNTIME_DIR") == "/tmp/pilot-t/run", "not the test desktop"
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "new"))
os.environ["PILOT_FORCE"] = "1"
from desk import Desk

LOG = os.path.join(here, "events-s")
app = subprocess.Popen(["/usr/bin/python3", os.path.join(here, "target.py"), LOG])
time.sleep(1.5)
desk = Desk(1280)
try:
    jpeg = desk.ask([["click", "400", "300"], ["click", "1279", "799"]])[1]
    with open(LOG) as f:
        got = [(e["x"], e["y"]) for e in map(json.loads, f) if e["kind"] == "press"]
    print("image", Image.open(io.BytesIO(jpeg)).size, "presses", got, "to_screen", desk.to_screen(400, 300))
    try:
        desk.ask([["click", "1280", "10"]])
    except RuntimeError as e:
        print("refused:", e)
finally:
    desk.stop()
    app.kill()
