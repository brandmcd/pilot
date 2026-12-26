"""The microphone and speech to text."""
import collections
import json
import os
import re
import select
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from common import HOME, log, plain

# Seconds of quiet: when to start transcribing, when to tell the app early, and when the phrase is over.
PAUSE, EARLY, DONE = 0.1, 0.18, 0.55
STOP_DONE, MAYBE_DONE, UNFINISHED_DONE = 0.25, 0.8, 1.0
STOPS = {"stop", "stop it", "stop that", "stop stop", "stop pilot", "pilot stop", "cancel", "cancel that"}
# A phrase ending in one of these probably goes on. "they" is how a cut-off "the" comes out.
UNFINISHED = set("and or but to the a an of with for from into my your then because if they um uh".split())
MAYBE_UNFINISHED = set("in on at that this is them".split())


def hold(words):
    """How long to stay quiet after these words before the phrase counts as finished."""
    said = plain(words)
    if said in STOPS:
        return STOP_DONE
    last = said.split()[-1:] or [""]
    return UNFINISHED_DONE if last[0] in UNFINISHED else MAYBE_DONE if last[0] in MAYBE_UNFINISHED else DONE


def microphones():
    """Names and descriptions of the microphones PipeWire knows about."""
    found = {}
    for item in json.loads(subprocess.run(["pw-dump"], capture_output=True, timeout=5).stdout):
        p = (item.get("info") or {}).get("props") or {}
        if p.get("media.class") == "Audio/Source":
            found[p["node.name"]] = p.get("node.description", p["node.name"])
    return found


class Ears:
    """The microphone: finds speech, shows it as it is spoken, and hands over each finished phrase."""

    RATE = 16000

    def __init__(self, app):
        self.app = app
        self.p = None
        self.generation = 0
        self.recording = threading.Lock()
        self.on = False
        self.speaking = False
        self.vad = None

    def load(self):
        import sherpa_onnx
        models = HOME / "models"
        nemo = next(models.glob("*parakeet_tdt_ctc_110m*"))
        self.model = sherpa_onnx.OfflineRecognizer.from_nemo_ctc(
            model=str(next(nemo.glob("model*.onnx"))), tokens=str(nemo / "tokens.txt"), num_threads=4)
        config = sherpa_onnx.VadModelConfig()
        config.silero_vad.model = str(models / "silero_vad.onnx")
        config.silero_vad.min_silence_duration = 0  # it judges each block; listen() does the timing
        config.silero_vad.min_speech_duration = 0
        config.sample_rate = self.RATE
        import numpy as np
        self.words(np.zeros(self.RATE, np.float32))  # the first decode is slow
        self.vad = sherpa_onnx.VadModel.create(config)

    def words(self, audio):
        s = self.model.create_stream()
        s.accept_waveform(self.RATE, audio)
        self.model.decode_stream(s)
        return s.result.text.strip()

    def switch(self, on):
        if self.vad is None or on == self.on:
            return
        self.generation += 1
        self.on = on
        if not on:
            p = self.p
            if p:
                p.terminate()
            return
        threading.Thread(target=self.run, args=(self.generation,), daemon=True).start()

    def source(self):
        """The chosen microphone, or the laptop's own. A Bluetooth one is never picked by itself, since
        using it drops the headphones to call quality."""
        found = self.found = microphones()
        if self.app.settings.get("mic") in found:
            return self.app.settings["mic"]
        return next((n for n, d in found.items() if "Digital Microphone" in d), None) or next(
            (n for n in found if n.startswith("alsa_input.")), None)

    def run(self, generation):
        command = ["pw-record", "--raw", "--rate", str(self.RATE), "--channels", "1", "--format", "s16",
                   "--latency", "40ms"]
        try:
            source = os.environ.get("PILOT_MIC") or self.source()
            if source:
                command += ["--target", source]
            if os.environ.get("PILOT_MIC"):
                command += ["-P", "node.dont-fallback=true"]  # a test must never hear the real microphone
            with self.recording:
                if generation != self.generation:
                    return
                with subprocess.Popen(command + ["-"], stdout=subprocess.PIPE) as p:
                    self.p = p
                    try:
                        self.listen(p, generation)
                    finally:
                        p.terminate()
                        self.p = None
                        self.speaking = False
        except Exception as e:
            log("microphone failed", type(e).__name__)
        with self.app.state:
            if generation == self.generation:
                self.on = False
                self.app.halt()
                self.app.show("The microphone stopped. Click the mic to try again.")

    def listen(self, p, generation):
        pool = ThreadPoolExecutor(2)  # transcribes while the loop keeps listening
        try:
            self.hear(p, generation, pool)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    def hear(self, p, generation, pool):
        import numpy as np
        rate, voice = self.RATE, self.app.voice
        heard, drawn = np.zeros(0, np.float32), 0
        loudest, chunks = 0, 0
        recent = collections.deque(maxlen=12)  # which of the last blocks held speech
        over = collections.deque(maxlen=12)  # and which held someone talking over Pilot
        quiet = run = 0  # samples since speech, and speech blocks in a row
        partial = final = None  # transcripts being made
        told = False  # the app has had this pause's early transcript
        self.vad.reset()
        pending = b""
        while generation == self.generation and select.select([p.stdout], [], [], 4)[0]:
            data = os.read(p.stdout.fileno(), 1024 - len(pending))
            if not data:
                break
            pending += data
            if len(pending) < 1024:
                continue
            data, pending = pending, b""
            chunk = np.frombuffer(data, np.int16).astype(np.float32) / 32768
            level = float(np.sqrt((chunk ** 2).mean()))
            self.app.level(level)
            loudest, chunks = max(loudest, level), chunks + 1
            if chunks == 250 and loudest < 0.0015:  # 8 seconds
                log(f"silent microphone, loudest {loudest:.5f}")
                if not self.app.busy:
                    self.app.show("This microphone is silent. Pick another from the ⋮ menu.")
            # user: False if this is Pilot's own voice, None if that cannot be told yet
            chunk, playing, user = voice.clean(chunk)
            speech = self.vad.is_speech(chunk) and user is not False
            heard = np.concatenate([heard, chunk])
            recent.append(speech)
            over.append(speech and playing and user is True)
            if sum(over) >= 8:
                over.clear()
                voice.barged = True
                voice.hush()
            if not self.speaking:
                need, of = (6, 12) if playing else (5, 8)
                if sum(list(recent)[-of:]) < need:
                    heard = heard[-int(0.85 * rate):]  # keep the moment before speech is detected
                    continue
                self.speaking, drawn = True, len(heard)
                quiet = run = 0
                partial = final = None
                voice.during, voice.barged = playing, any(over)
                self.app.speech_began()
                continue
            voice.during = voice.during or playing
            run = run + 1 if speech else 0
            if run >= 2 or (speech and not quiet):
                quiet, final, told = 0, None, False
            else:
                quiet += len(chunk)
            if partial and partial.done():
                words, partial = partial.result(), None
                if not quiet and generation == self.generation:
                    self.app.hearing(words)
            if not quiet and not partial and len(heard) - drawn > 0.5 * rate:
                drawn = len(heard)
                partial = pool.submit(self.words, heard)
            full = len(heard) >= 60 * rate
            if (quiet >= PAUSE * rate or full) and not final:
                final = pool.submit(self.words, heard)
            if not final or not (final.done() or full):
                continue
            said = final.result()
            if voice.during:  # Pilot's own "Done." at the front, picked up as he began
                said = re.sub(r"^done\b[\s.,!]*(?=\w)", "", said, flags=re.I)
            wait = hold(said)
            if not told and quiet >= EARLY * rate and wait < UNFINISHED_DONE and said and not voice.echo(said):
                told = True
                early = getattr(self.app, "early", None)
                if early and generation == self.generation:
                    early(said)
            if quiet < wait * rate and not full:
                continue
            log(f"heard {len(heard) / rate:.1f} s, final {quiet / rate:.2f} s after speech")
            if voice.during and [w for w in plain(said).split() if w not in voice.saying] in (["stop"], ["stoped"]):
                said = "Stop"  # the rest was left over from Pilot's own voice
            heard = heard[:0]
            recent.clear()
            partial = final = None
            told = False
            with self.app.state:
                if generation == self.generation and p.poll() is None:
                    self.app.heard(said)
                self.speaking = False
