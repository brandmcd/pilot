"""Speech timing and echo handling, without a desktop or the models."""
import os
import threading
import time
import unittest
from unittest.mock import Mock

import ears
import voice

try:
    import numpy as np
except ImportError:
    np = None


class Words(unittest.TestCase):
    def test_wait_depends_on_how_the_phrase_ends(self):
        self.assertEqual(ears.hold("Stop."), ears.STOP_DONE)
        self.assertEqual(ears.hold("Open the calculator"), ears.DONE)
        self.assertEqual(ears.hold("I want you to"), ears.UNFINISHED_DONE)
        self.assertEqual(ears.hold("Open the settings in"), ears.MAYBE_DONE)

    def test_pieces(self):
        self.assertEqual(voice.pieces("Opened it, and it is loading. All set."),
                         ["Opened it,", "and it is loading.", "All set."])
        self.assertEqual(voice.pieces("Yes, it is."), ["Yes, it is."])

    def test_echo_only_during_a_reply(self):
        v = voice.Voice(Mock())
        v.saying = "i opened the calculator".split()
        self.assertFalse(v.echo("opened the calculator"))
        v.during = True
        self.assertTrue(v.echo("opened the calculator"))
        self.assertFalse(v.echo("stop"))


@unittest.skipUnless(np, "needs numpy")
class Audio(unittest.TestCase):
    def test_trim(self):
        sound = np.concatenate([np.zeros(8000), np.ones(1600) * .5, np.zeros(8000)])
        self.assertEqual(len(voice.trim(sound, 16000)), 320 + 1599 + 1920)

    def test_canceller_hears_someone_else_over_the_echo(self):
        rng = np.random.RandomState(0)
        played = (rng.randn(512 * 150) * .1).astype(np.float32)
        mic = np.concatenate([np.zeros(300), played[:-300] * .8]).astype(np.float32)
        mic[512 * 120:512 * 135] += (rng.randn(512 * 15) * .1).astype(np.float32)
        canceller = voice.EchoCanceller()
        user = [canceller.process(mic[i:i + 512], played[i:i + 512])[1] for i in range(0, len(mic), 512)]
        self.assertLessEqual(sum(map(bool, user[40:120])), 4)
        self.assertGreaterEqual(sum(map(bool, user[120:135])), 12)

    def test_early_words_then_the_phrase(self):
        app = Mock(busy=False, state=threading.RLock())
        app.level.side_effect = lambda value: time.sleep(0.001)  # a microphone never runs ahead of the transcripts
        app.voice.clean.side_effect = lambda block: (block, False, True)
        app.voice.during = app.voice.barged = False
        app.voice.echo.return_value = False
        e = ears.Ears(app)
        e.words = lambda audio: "Scroll down"
        e.vad = Mock()
        e.vad.is_speech.side_effect = lambda block: bool(block[0])
        r, w = os.pipe()
        blocks = [8000] * 20 + [0] * 8 + [8000] * 5 + [0] * 30  # with a pause of a quarter second
        os.write(w, b"".join(np.full(512, level, np.int16).tobytes() for level in blocks))
        os.close(w)
        with os.fdopen(r, "rb", 0) as out:
            e.listen(Mock(stdout=out, poll=lambda: None), e.generation)
        app.heard.assert_called_once_with("Scroll down")
        app.early.assert_called_with("Scroll down")


if __name__ == "__main__":
    unittest.main()
