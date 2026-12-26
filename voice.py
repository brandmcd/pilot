"""Speaks replies."""
import difflib
import os
import re
import subprocess
import threading
import time

from common import HOME, log, plain


def pcm(samples):
    import numpy as np
    return (np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes()


class Voice:
    """Speaks replies with a local model, and recognises its own words when the microphone hears them."""

    def __init__(self, app):
        self.app = app
        self.model = self.p = None
        self.turn = 0
        self.saying, self.until = [], 0  # the words being spoken, and when their echo has faded
        self.lock = threading.Lock()

    def load(self):
        import sherpa_onnx as s
        folder = next((HOME / "models").glob("*supertonic*"))
        part = lambda name: str(next(folder.glob(name + "*")))
        self.model = s.OfflineTts(s.OfflineTtsConfig(model=s.OfflineTtsModelConfig(
            supertonic=s.OfflineTtsSupertonicModelConfig(
                duration_predictor=part("duration_predictor"), text_encoder=part("text_encoder"),
                vector_estimator=part("vector_estimator"), vocoder=part("vocoder"), tts_json=part("tts"),
                unicode_indexer=part("unicode_indexer"), voice_style=part("voice")), num_threads=4)))
        self.how = s.GenerationConfig()
        self.how.sid = 5  # 0 to 4 are female, 5 to 9 male
        self.how.num_steps, self.how.speed, self.how.extra = 5, 1.15, {"lang": "en"}

    def say(self, words):
        self.hush()
        if self.model and self.app.settings.get("voice", True):
            threading.Thread(target=self.run, args=(words, self.turn), daemon=True).start()

    def hush(self):
        self.turn += 1
        p = self.p
        if p:
            p.kill()
            self.until = min(self.until, time.monotonic() + 0.7)

    def run(self, words, turn):
        words = re.sub(r"https?://\S+", "the link", re.sub(r"[*_`#]", "", words))
        with self.lock:
            if turn != self.turn:
                return
            begin = time.monotonic()
            command = ["pw-play", "--raw", "--rate", str(self.model.sample_rate), "--channels", "1",
                       "--format", "s16", "--latency", "60ms"]
            if os.environ.get("PILOT_SPEAKER"):
                command += ["--target", os.environ["PILOT_SPEAKER"], "-P", "node.dont-fallback=true"]  # tests only
            self.p = subprocess.Popen(command + ["-"], stdin=subprocess.PIPE)
            self.saying, self.until = plain(words).split(), float("inf")
            end = 0
            try:
                for part in re.split(r"(?<=[.!?;:])\s+", words):
                    if turn != self.turn:
                        break
                    sound = self.model.generate(part, self.how)
                    if not end:
                        log(f"voice began after {time.monotonic() - begin:.2f} s")
                    end = max(end, time.monotonic()) + len(sound.samples) / sound.sample_rate
                    self.p.stdin.write(pcm(sound.samples))
                    self.p.stdin.flush()
                self.p.communicate()
            except (OSError, ValueError):
                pass  # hushed
            finally:
                p, self.p = self.p, None
                p.kill()
                p.wait()
                try:
                    p.stdin.close()
                except OSError:
                    pass
                self.until = time.monotonic() + 1

    def echo(self, words):
        """Whether these words are mostly Pilot's own voice coming back through the microphone."""
        heard = plain(words).split()
        if time.monotonic() > self.until or not heard:
            return False
        known = [w for w in heard if difflib.get_close_matches(w, self.saying, 1, 0.7)]
        return len(known) >= 0.6 * len(heard)
