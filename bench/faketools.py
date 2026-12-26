"""Pilot's real tool list with a fake app behind it, for timing the model alone."""
import base64
import json
import os
import sys
import time

here = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault("PILOT_SOCK", "unused")
exec(open(os.path.join(here, "tools.py")).read().split("output = threading.Lock()")[0])


def run(name, args):
    with open(os.environ["FAKE_LOG"], "a") as f:
        f.write(json.dumps({"at": time.time(), "name": name, "args": args}) + "\n")
    out = [{"type": "text", "text": "Done. The task is complete."}]
    image = os.environ.get("FAKE_IMG")
    if image:
        data = base64.b64encode(open(image, "rb").read()).decode()
        out.append({"type": "image", "data": data, "mimeType": "image/jpeg"})
    return {"content": out}


for line in sys.stdin:
    m = json.loads(line)
    if "id" in m and "method" in m:
        print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": answer(m["method"], m.get("params") or {})}),
              flush=True)
