"""Speaks replies."""
import collections
import difflib
import fcntl
import os
import re
import subprocess
import threading
import time

from common import HOME, log, plain


def pcm(samples):
    import numpy as np
    return (np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes()


# Made once at start, so these begin at once.
COMMON = ("Done.", "Okay.", "Click Allow if you want me to go ahead.")


def pieces(words):
    """Split a reply at its pauses, so that a short first piece can play while the rest is made."""
    parts = [p for p in re.split(r"(?<=[.!?;:])\s+", words.strip()) if p]
    if not parts:
        return []
    cut = re.match(r"(\S+(?:\s+\S+)*?,)\s+(.+)", parts[0])
    if cut and (len(cut[1].split()) > 1 or plain(cut[1]) in ("done", "okay")):
        parts[:1] = [cut[1], cut[2]]
    # Long pieces take longer to make than the one before takes to play, so cut them at commas too.
    return parts[:1] + [p for part in parts[1:] for p in (re.split(r"(?<=,)\s+", part) if len(part) > 60 else [part])]


def trim(samples, rate):
    """Drop the silence around a piece. Short ones start with up to 0.8 s of it."""
    import numpy as np
    samples = np.asarray(samples, np.float32)
    loud = np.nonzero(np.abs(samples) > 0.01)[0]
    if not len(loud):
        return samples[:0]
    return samples[max(0, loud[0] - int(0.02 * rate)):loud[-1] + int(0.12 * rate)]


class EchoCanceller:
    """Subtracts what the speakers are known to play from the microphone, and says whether more is left.

    Adapted from echo.py in TuxDive (github.com/NeelParekh17/TuxDive), MIT licence: a partitioned block
    frequency domain Kalman filter that learns the way from the speakers to the microphone.
    """

    SUB, PARTS = 128, 40  # learns every 8 ms, and covers 320 ms of delay and room

    def __init__(self):
        import numpy as np
        shape = self.PARTS, self.SUB + 1
        self.x = np.zeros(shape, complex)  # spectra of the last played blocks
        self.path = np.zeros(shape, complex)
        self.unsure = np.ones(shape)
        self.other = np.full(self.SUB + 1, 1e-3)  # power of what is not echo
        self.old = np.zeros(self.SUB)
        self.leak, self.trained = 1.0, 0
        self.played = collections.deque([0.0] * 10, maxlen=10)  # RMS of the last played blocks
        self.heard = collections.deque(maxlen=200)  # microphone as a part of that
        self.echoes = collections.deque([0.0] * 6, maxlen=6)
        self.room = collections.deque(maxlen=150)

    def subtract(self, mic, played):
        import numpy as np
        n = self.SUB
        self.x = np.roll(self.x, 1, axis=0)
        self.x[0] = np.fft.rfft(np.concatenate([self.old, played]))
        self.old = played
        power = np.abs(self.x) ** 2
        if power.sum() < 1e-3:
            return mic
        err = mic - np.fft.irfft((self.path * self.x).sum(axis=0))[n:]
        spec = np.fft.rfft(np.concatenate([np.zeros(n), err]))
        self.other = 0.8 * self.other + 0.2 * np.abs(spec) ** 2
        gain = self.unsure / (0.5 * (self.unsure * power).sum(axis=0) + self.other + 1e-8)
        w = np.fft.irfft(gain * self.x.conj() * spec, axis=1)
        w[:, n:] = 0
        self.path += np.fft.rfft(w, axis=1)
        self.unsure = np.maximum(self.unsure * (1 - 0.5 * gain * power), 0)
        self.unsure = 0.99 ** 2 * self.unsure + (1 - 0.99 ** 2) * np.abs(self.path) ** 2 + 1e-10
        return mic - np.fft.irfft((self.path * self.x).sum(axis=0))[n:]

    def process(self, mic, played):
        """(the block without echo, whether someone else is talking; None if that cannot be told yet)"""
        import numpy as np
        n = self.SUB
        err = np.concatenate([self.subtract(mic[i:i + n], played[i:i + n]) for i in range(0, len(mic), n)])
        rms = lambda a: float(np.sqrt(np.mean(np.square(a))))
        self.played.append(rms(played))
        if max(self.played) <= 1e-4:
            self.room.append(rms(mic))
            return mic, True
        echo, left = rms(mic - err), rms(err)
        ratio = left / (echo + 1e-9)
        self.echoes.append(echo)
        if echo > 1e-4 and ratio < 0.5:
            self.trained = min(self.trained + 1, 1000)
        user = None
        if self.trained >= 10:
            room = float(np.median(self.room)) if len(self.room) >= 10 else 0
            user = ratio > max(0.35, 2.5 * self.leak) and left > max(0.2 * max(self.echoes), 1.5 * room, 5e-4)
            if not user and echo > 1e-4:
                self.leak += 0.05 * (min(ratio, 1) - self.leak)
        # Headphones or quiet speakers leave nothing to learn from: then the user is just much louder.
        loudest = max(self.played)
        if loudest > 0.02:
            self.heard.append(rms(mic) / loudest)
        if len(self.heard) >= 15 and (usual := float(np.quantile(self.heard, 0.4))) <= 0.15:
            user = rms(mic) > max(3 * usual * max(loudest, 0.02), 0.006)
        return err.astype(np.float32), user


class Voice:
    """Speaks replies with a local model, and keeps its own voice out of what the microphone hears."""

    def __init__(self, app):
        self.app = app
        self.model = self.p = None
        self.turn = 0
        self.saying = []  # the words being spoken
        self.during = self.barged = False  # set by ears: the phrase overlaps a reply, and is someone else
        self.ref, self.began, self.fresh = None, 0, False  # what is being played, at the microphone's rate
        self.canceller = None
        self.cache = {}
        self.lock = threading.Lock()

    def load(self):
        import sherpa_onnx as s
        folder = next((HOME / "models").glob("*supertonic*"))
        part = lambda name: str(next(folder.glob(name + "*")))
        model = s.OfflineTts(s.OfflineTtsConfig(model=s.OfflineTtsModelConfig(
            supertonic=s.OfflineTtsSupertonicModelConfig(
                duration_predictor=part("duration_predictor"), text_encoder=part("text_encoder"),
                vector_estimator=part("vector_estimator"), vocoder=part("vocoder"), tts_json=part("tts"),
                unicode_indexer=part("unicode_indexer"), voice_style=part("voice")), num_threads=2)))  # 4 and more are slower here
        self.how = s.GenerationConfig()
        self.how.sid = 5  # 0 to 4 are female, 5 to 9 male
        self.how.num_steps, self.how.speed, self.how.extra = 5, 1.15, {"lang": "en"}
        self.how.sid = 5  # voices 5 to 9 are male
        self.canceller = EchoCanceller()
        for words in COMMON:
            self.cache[plain(words)] = self.make(model, words)
        self.model = model

    def make(self, model, words):
        sound = model.generate(words, self.how)
        self.rate = sound.sample_rate
        return trim(sound.samples, self.rate)

    def say(self, words):
        self.hush()
        if self.model and self.app.settings.get("voice", True):
            threading.Thread(target=self.run, args=(words, self.turn), daemon=True).start()

    def hush(self):
        self.turn += 1
        p = self.p
        if p:
            p.kill()
            ref = self.ref
            if ref is not None:  # the rest is never heard
                self.ref = ref[:int((time.monotonic() - self.began + 0.1) * 16000)]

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
            # Room for the whole reply, so that making the next piece never waits for playing.
            fcntl.fcntl(self.p.stdin, fcntl.F_SETPIPE_SZ, 1 << 20)
            self.saying = plain(words).split()
            end = 0
            try:
                for part in pieces(words):
                    if turn != self.turn:
                        break
                    sound = self.cache.get(plain(part))
                    if sound is None:
                        sound = self.make(self.model, part)
                    if turn != self.turn or not len(sound):
                        continue
                    now = time.monotonic()
                    if not end:
                        log(f"voice began after {now - begin:.2f} s")
                    # The player holds a little sound, so only a longer gap is heard.
                    late = bool(end) and now > end + 0.1
                    if late:
                        log(f"voice gap {now - end:.2f} s")
                    # After a gap the player's delay is unknown again, so the canceller finds it anew.
                    self.note(sound, not end or late)
                    end = max(end, now) + len(sound) / self.rate
                    self.p.stdin.write(pcm(sound))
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

    def note(self, sound, restart):
        """Remember what is played, for the echo canceller."""
        import numpy as np
        small = np.interp(np.arange(0, len(sound), self.rate / 16000), np.arange(len(sound)), sound)
        if restart or self.ref is None:
            self.ref, self.began, self.fresh = small.astype(np.float32), time.monotonic(), True
        else:
            self.ref = np.concatenate([self.ref, small]).astype(np.float32)

    def clean(self, block):
        """Called with every microphone block. Returns it without Pilot's voice, whether Pilot is
        audible, and whether someone else is talking (None if that cannot be told yet)."""
        import numpy as np
        if self.fresh:
            self.fresh, self.shift, self.count, self.mic = False, None, 0, []
        ref = self.ref
        if ref is None:
            return block, False, True
        self.count += len(block)
        if self.shift is None:
            # Each player starts after a different delay, so find it first from the sound itself.
            self.mic.append(block)
            if self.count < min(11200, len(ref) + 6000):
                return block, True, False if self.canceller.trained >= 10 else None
            mic = np.concatenate(self.mic)
            n = 1 << 15
            match = np.fft.irfft(np.fft.rfft(mic, n) * np.conj(np.fft.rfft(ref[:len(mic)], n)))[:8000]
            self.shift = max(0, int(np.argmax(np.abs(match))) - 480)
            # Catch up on the blocks so far, or the first ones after this would sound like someone else.
            for i, past in enumerate(self.mic[:-1]):
                self.cancel(past, ref, i * len(block) - self.shift)
        at = self.count - len(block) - self.shift
        if at > len(ref) + 8000:
            if self.ref is ref:
                self.ref = None
            return block, False, True
        block, user = self.cancel(block, ref, at)
        return block, True, user

    def cancel(self, block, ref, at):
        """Take out what was played from sample `at` of the reply."""
        import numpy as np
        played = np.zeros(len(block), np.float32)
        part = ref[max(0, at):max(0, at + len(block))]
        played[len(block) - len(part) if at < 0 else 0:][:len(part)] = part
        return self.canceller.process(block, played)

    def echo(self, words):
        """Whether these words are Pilot's own voice coming back through the microphone."""
        heard = plain(words).split()
        if not self.during or not heard:
            return False
        known = [w for w in heard if difflib.get_close_matches(w, self.saying, 1, 0.7)]
        # Where the canceller says someone else is talking, only a near copy counts.
        return len(known) >= (0.9 if self.barged else 0.6) * len(heard)
