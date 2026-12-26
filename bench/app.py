"""Time brains.py itself with a stub app: start-up, then one click instruction per new process.

Argument: {"models": [...], "idle": seconds between start and instruction, "turns": 2}. Run on the laptop
in a folder holding brains.py, common.py, pilot.py, tools.py, shared.py and screen.jpg (see run.sh).
"""
import json
import sys
import threading
import time

import brains
from shared import calls, image, prompt


class App:
    def __init__(self, model):
        self.model, self.prompt = model, prompt("full")
        self.state, self.done = threading.RLock(), threading.Event()

    def saying(self, words):
        pass

    def finished(self, words):
        self.said = words
        self.done.set()


def tools(brain):
    """Swap Pilot's tool server for the fake one, which notes when each call arrives."""
    begin = type(brain).begin

    def fake():
        work, server = begin(brain)
        server["args"] = [str(brains.HOME / "faketools.py")]
        server["env"].update(FAKE_LOG=str(brains.HOME / "app.jsonl"), FAKE_IMG=str(brains.HOME / "s1920q80.jpg"))
        return work, server
    brain.begin = fake


plan = json.loads(sys.argv[1])
jpeg = open(image(), "rb").read()
for model in plan["models"]:
    app = App(model)
    brain = (brains.CodexBrain if model.startswith("gpt-") else brains.Brain)(app)
    tools(brain)
    born = time.time()
    brain.start()
    brain.warmed.wait(30)
    out = {"model": model, "warm_s": round(time.time() - born, 2), "turns": []}
    time.sleep(plan.get("idle", 0))
    for words in ("Click the menu button with three lines in the editor window.",
                  "Now click the close button of the editor window.")[:plan.get("turns", 2)]:
        calls(str(brains.HOME / "app.jsonl"))
        app.done.clear()
        begin = time.time()
        brain.send(brain.p, words, jpeg)
        app.done.wait(40)
        got = calls(str(brains.HOME / "app.jsonl"))
        out["turns"].append({"tool": got and round(got[0]["at"] - begin, 2), "done": round(time.time() - begin, 2),
                             "call": got and got[0]["args"].get("actions", [None])[0], "said": app.said[:60]})
    brain.quit()
    print(json.dumps(out), flush=True)
