# Pilot

Talk to an Ubuntu (GNOME, Wayland) laptop and it does what you ask, in the style of OpenAI's Skydive, which has no Linux version. Open it from the desktop icon or with Ctrl+Alt+Space, then speak.

- Speak at any time. A correction during a task reaches Claude before its next action.
- Say "stop", press the red Stop button, or use the shortcut. Mouse and keyboard activity no longer pauses Pilot. Stop before taking control so actions go to the right window.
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

`test/go.sh` runs a separate copy in an invisible GNOME desktop on the laptop, with a virtual microphone fed by `c1.wav` to `c4.wav`. It does not touch the real screen, speakers, microphone or installed copy, but apps it opens use the real home folder.

Run `python3 -m unittest discover -s test` from the repo to check stop, approval and failure handling without a desktop.

## Chat control

The VPS runs `remote/laptop` and `remote/mcp_server.py` from the same directory as `remote/daemon.py`. Each new session sends the daemon over SSH. A red **Stop Pilot** button appears at the lower left of the primary display. Pressing it ends sharing, interrupts the batch and blocks new remote sessions for the rest of the login until Brandon asks to resume. Use the resume tool or `laptop resume` then take a fresh look. Normal session cleanup with `laptop stop` does not set this block.

The voice app has its own red square on the bar. Each button stops its own session. Mouse movement and typing never signal a takeover. The screen lock and approval checks still apply.

Test both buttons on a private display with GTK 3, Xvfb and xdotool installed. Run from a disposable checkout with a private runtime directory.

```sh
GIO_USE_VFS=local PYTHONPATH=. dbus-run-session -- xvfb-run -a sh -c 'PILOT_TEST_XVFB=$DISPLAY /usr/bin/python3 test/manual_stop.py'
```
