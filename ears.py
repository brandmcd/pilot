"""The microphone and speech to text."""
import json
import os
import select
import subprocess
import threading
import time

from common import HOME, log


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
        config.silero_vad.min_silence_duration = 0.4
        config.silero_vad.min_speech_duration = 0.2
        config.silero_vad.max_speech_duration = 60
        config.sample_rate = self.RATE
        self.vad = sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=90)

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
        import numpy as np
        heard, drawn = np.zeros(0, np.float32), 0
        loudest, chunks = 0, 0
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
            self.vad.accept_waveform(chunk)
            heard = np.concatenate([heard, chunk])
            if self.vad.is_speech_detected():
                if not self.speaking:
                    self.speaking, drawn = True, len(heard)
                    self.app.speech_began()
                elif len(heard) - drawn > 0.5 * self.RATE and np.max(np.abs(chunk)) > 0.01:
                    drawn = len(heard)
                    words = self.words(heard)
                    if generation == self.generation:
                        self.app.hearing(words)
            elif self.speaking:
                begin = time.monotonic()
                # Skip part of the silence that ended the phrase.
                said = self.words(heard[:-int(0.25 * self.RATE)] if len(heard) < 60 * self.RATE else heard)
                log(f"heard {len(heard) / self.RATE:.1f} s, transcribed in {time.monotonic() - begin:.2f} s")
                heard = heard[:0]
                with self.app.state:
                    if generation == self.generation and p.poll() is None:
                        self.app.heard(said)
                    self.speaking = False
            else:
                heard = heard[-int(0.5 * self.RATE):]  # keep the moment before speech is detected
            while not self.vad.empty():
                self.vad.pop()
