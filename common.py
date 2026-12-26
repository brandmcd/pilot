"""Paths, settings and small helpers shared by the parts of Pilot."""
import os
import re
import shutil
import time
from pathlib import Path

HOME = Path(__file__).resolve().parent
RUN = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
SOCK = os.environ.get("PILOT_SOCK") or str(RUN / "pilot.sock")
SETTINGS = Path(os.environ.get("PILOT_SETTINGS") or Path.home() / ".config/pilot.json")
CODEX = shutil.which("codex") or "/usr/lib/chatgpt/resources/codex"  # inside OpenAI's ChatGPT app
MODELS = {"sonnet": "Claude Sonnet", "opus": "Claude Opus", "fable": "Claude Fable", "haiku": "Claude Haiku",
          "gpt-6.1-terra": "GPT-6.1 Terra"}  # the other GPT models are added once Codex lists them


def log(*words):
    """Timings and states only, never what was said or shown."""
    print(time.strftime("%H:%M:%S"), *words, flush=True)


def text(words):
    return {"type": "text", "text": words}


def plain(words):
    return " ".join(re.sub(r"[^a-z' ]", " ", words.lower()).split())
