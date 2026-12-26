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

    def test_stop_during_rest(self):
        a = self.app
        a.rest = a.halt
        self.act()
        a.desk.ask.assert_not_called()

    def test_correction_during_rest(self):
        a = self.app
        a.rest = lambda: a.instruct("instead")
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
        a.rest = Mock()
        a.desk.ask.side_effect = pilot.SessionClosed("closed")
        self.act()
        self.assertFalse(a.busy)
        a.desk.ask.assert_called_once()

    def test_quit_during_rest(self):
        a = self.app
        with patch.object(pilot, "Path"):
            a.rest = a.quit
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
