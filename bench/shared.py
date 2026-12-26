"""What both timing scripts share: Pilot's prompt, the screenshot and the fake tool log."""
import io
import json
import os
import re

here = os.path.dirname(os.path.abspath(__file__))
TINY = "You are Pilot. You operate a laptop through the pilot tools. Act straight away."


def prompt(kind):
    if kind != "full":
        return TINY if kind == "tiny" else kind
    from gi.repository import Gio
    words = re.search(r'PROMPT = """(.*?)"""', open(os.path.join(here, "pilot.py")).read(), re.S).group(1)
    return words + ", ".join(sorted(a.get_display_name() for a in Gio.AppInfo.get_all() if a.should_show()))


def image(width=1920, quality=80, tag=""):
    """The screenshot at a width and JPEG quality, written beside this file."""
    from PIL import Image
    path = os.path.join(here, f"s{width}q{quality}{tag}.jpg")
    im = Image.open(os.path.join(here, "screen.jpg")).convert("RGB")
    if width != im.width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    im.save(path, "JPEG", quality=quality)
    return path


def calls(path):
    try:
        out = [json.loads(line) for line in open(path)]
        os.unlink(path)
        return out
    except OSError:
        return []
