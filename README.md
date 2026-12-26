# Pilot

Talk to an Ubuntu (GNOME, Wayland) laptop and it does what you ask, in the style of OpenAI's Skydive, which has no Linux version. Open it from the desktop icon or with Ctrl+Alt+Space, then speak.

- Speak at any time. A correction during a task reaches Claude before its next action.
- Say "stop", click the stop button, press the shortcut, or touch the mouse or keyboard while it acts.
- Sending, buying, deleting and similar steps wait for a click on Allow. Claude is instructed to ask first; the app cannot tell on its own which clicks are risky.
- Scroll over a long reply to read the rest.
- Locking the screen stops the task and mutes Pilot. Click the mic after unlocking.
- Say "close Pilot" to quit. The microphone turns off after 10 quiet minutes.
- Pilot uses the laptop's own microphone. Pick another from the ⋮ menu.

## How it works

| File | Job |
|---|---|
| `pilot.py` | The app: instructions, stop, approvals, tool calls |
| `ears.py` | Microphone and speech to text |
| `voice.py` | Spoken replies, and keeping them out of the microphone |
| `instant.py` | Simple commands (open, scroll, tabs, zoom, volume) that run without a model |
| `brains.py` | Claude (through Claude Code) and GPT (through Codex) |
| `desk.py` | Runs `daemon.py` and keeps the current screenshot |
| `bar.py` | The bar, the approval card and the pointer ring (GTK 3 through XWayland) |
| `daemon.py` | Screen capture, mouse and keyboard through GNOME's Mutter |
| `tools.py` | MCP server that passes Claude's tool calls to the app |
| `install.sh` | Installs the app, speech model, icon and shortcut on the laptop |

Speech becomes text on the laptop (Parakeet 110M and Silero VAD, through sherpa-onnx) and audio is never saved. The text and screenshots go to the chosen model, through the laptop's Claude Code or ChatGPT sign-in, and use that subscription. The model gets only Pilot's tools, with no shell or file access. Replies are spoken by Supertonic, also on the laptop.

`daemon.py` started as a copy of the one in laptop-control and adds a fix for GNOME dropping the first key of a session.

Work starts 0.18 s into a pause, and is corrected if you go on talking. [SPEED.md](SPEED.md) has the timings and what limits them. The echo canceller in `voice.py` is adapted from [TuxDive](https://github.com/NeelParekh17/TuxDive) (MIT).

## Testing

`test/go.sh` runs a separate copy in an invisible GNOME desktop on the laptop, with a virtual microphone fed by `c1.wav` to `c4.wav`. It does not touch the real screen, speakers, microphone or installed copy, but apps it opens use the real home folder. Real key presses still trip the takeover check there, so `t start` turns that check off; use `FORCE= t start` to turn it on.

Run `python3 -m unittest discover -s test` from the repo to check stop, approval and failure handling without a desktop.
