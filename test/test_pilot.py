"""Run from the repo with python3 -m unittest discover -s test."""
import threading
import unittest
from unittest.mock import Mock, patch

import pilot


class Races(unittest.TestCase):
    def setUp(self):
        with patch.dict("sys.modules", bar=Mock(installed_apps=dict)):
            self.app = a = pilot.App()
        a.busy = True
        a.turn = object()
        a.brain = Mock()
        a.desk = Mock()
        a.desk.ask.return_value = None, b""
        a.bar.later.side_effect = lambda fn, *args: fn(*args)

    def act(self):
        self.app.tool("act", {"actions": [["type", "old"]]}, self.app.brain.session)

    def test_stop_during_bar_setup(self):
        a = self.app
        a.bar.passable.side_effect = lambda on: on and a.halt()
        self.act()
        a.desk.ask.assert_not_called()

    def test_correction_during_bar_setup(self):
        a = self.app
        a.bar.passable.side_effect = lambda on: on and a.instruct("instead")
        self.act()
        a.desk.ask.assert_not_called()

    def test_stop_during_speech(self):
        a = self.app
        a.apps = {"Calculator": Mock()}
        a.ears.speaking = True

        def stop(_):
            a.halt()
            a.ears.speaking = False

        with patch("time.sleep", stop):
            a.tool("open", {"target": "Calculator"}, a.brain.session)
        a.bar.launch.assert_not_called()

    def test_exit_during_confirmation(self):
        a = self.app
        opened = threading.Event()
        a.bar.open_card.side_effect = lambda *args: opened.set()
        worker = threading.Thread(target=a.tool, args=("confirm", {"action": "test"}, a.brain.session), daemon=True)
        worker.start()
        self.assertTrue(opened.wait(1))
        a.finished("Claude closed")
        worker.join(.2)
        try:
            self.assertFalse(worker.is_alive())
        finally:
            a.decide(False)

    def test_switch_while_busy(self):
        with patch.object(pilot, "SETTINGS"), patch.object(self.app, "brain"):
            self.app.choose("haiku")
        self.assertFalse(self.app.busy)

    def test_old_session(self):
        a = self.app
        a.tool("act", {"actions": [["type", "old"]]}, "expired")
        a.desk.ask.assert_not_called()

    def test_no_input_during_approval(self):
        a = self.app
        a.approval = {"event": threading.Event()}
        a.tool("act", {"actions": [["click", "99", "99"]]}, a.brain.session)
        a.desk.ask.assert_not_called()
        self.assertFalse(a.approval["event"].is_set())

    def test_lock_during_approval(self):
        a = self.app
        a.ears.vad = Mock()
        a.ears.on = True
        card = a.approval = {"event": threading.Event()}
        a.screen_lock(True)
        a.instruct("old")
        self.assertFalse(a.busy)
        self.assertFalse(a.ears.on)
        self.assertTrue(card["event"].is_set())
        self.assertFalse(card["allowed"])

    def test_daemon_dies_during_action(self):
        a = self.app
        a.desk.ask.side_effect = pilot.SessionClosed("closed")
        self.act()
        self.assertFalse(a.busy)
        a.desk.ask.assert_called_once()

    def test_quit_during_bar_setup(self):
        a = self.app
        with patch.object(pilot, "Path"):
            a.bar.passable.side_effect = lambda on: on and a.quit()
            self.act()
        a.desk.ask.assert_not_called()
        a.instruct("old")
        self.assertFalse(a.busy)

    def test_stop_during_transcription(self):
        a = self.app
        a.ears.speaking = True
        a.halt()
        with patch.object(a, "instruct") as instruct:
            a.heard("old")
            instruct.assert_not_called()
            a.speech_began()
            a.heard("new")
            instruct.assert_called_once_with("new")

    def test_parallel_action_is_not_queued(self):
        a = self.app
        a.in_tool = True
        self.act()
        a.desk.ask.assert_not_called()


class Early(unittest.TestCase):
    """Work begun in a pause, before the phrase was surely over."""

    def setUp(self):
        with patch.dict("sys.modules", bar=Mock(installed_apps=lambda: {"Calculator": Mock()})):
            self.app = a = pilot.App()
        a.brain, a.desk, a.ears, a.voice = Mock(), Mock(), Mock(speaking=True), Mock()
        a.voice.echo.return_value = False
        a.desk.ask.return_value = None, b""
        self.begun = []
        thread = patch.object(pilot.threading, "Thread", side_effect=lambda target, args=(), **k: Mock(
            start=lambda: self.begun.append((target.__name__, args[0] if args else None))))
        thread.start()
        self.addCleanup(thread.stop)

    def test_same_phrase_runs_once(self):
        for words in ("open the calculator", "please fix the title"):
            self.begun.clear()
            self.app.busy = False
            self.app.early(words)
            self.app.heard(words + ".")
            self.assertEqual(len(self.begun), 1)

    def test_more_words_reach_the_model(self):
        a = self.app
        a.early("write a new note")
        a.heard("write a new note about the meeting")
        self.assertEqual(len(self.begun), 1)
        self.assertIn("about the meeting", a.waiting[0])
        with self.assertRaises(RuntimeError):
            a.check(a.turn)

    def test_digits_count_as_more_words(self):
        a = self.app
        a.early("change the number to 734")
        a.heard("change the number to 734 555 1234")
        self.assertIn("1234", a.waiting[0])

    def test_muting_drops_an_unfinished_phrase(self):
        a = self.app
        a.early("write a new note")
        a.mic(False)
        self.assertFalse(a.busy)

    def test_model_types_after_an_app_opens(self):
        a = self.app
        a.instruct("open the calculator and type 5")
        a.ears.speaking = False
        with patch.object(a, "send") as send, patch.object(a, "launch"):
            a.do_known([("open", "Calculator"), ("act", [["type", "5"]])], "Done", "words", a.turn)
        self.assertIn("already opened Calculator", send.call_args[0][0])
        self.assertTrue(all(call[0][0] == [] for call in a.desk.ask.call_args_list))

    def test_answer_waits_for_the_rest(self):
        a = self.app
        a.early("what is this window")
        a.finished("A window.")
        self.assertTrue(a.busy)
        a.voice.say.assert_not_called()

    def test_scroll_does_the_rest_only(self):
        a = self.app
        a.early("scroll down")
        a.busy = False
        a.heard("scroll down three times")
        self.assertEqual(self.begun[-1][1], [("act", [["scroll", "10"]])])

    def test_typing_waits_for_the_whole_phrase(self):
        for words in ("type hello", "paste that", "go back", "stop", "open", "actually no"):
            self.app.early(words)
        self.assertEqual(self.begun, [])
