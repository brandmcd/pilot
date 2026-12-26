# How fast Pilot can be

Measured on the Lenovo (i7-1355U, power-saver profile, Wi-Fi) on 2026-12-26 with `bench/spoken.py` and `bench/codex.py`. Times start when the recorded speech ends. The old version is commit 61ed2c7. Each spoken row is one or two runs, so read the figures as sizes, not averages.

| Spoken instruction | Old: first action | New: first action | Old: finished | New: finished |
|---|---|---|---|---|
| "Open the calculator" | 5.41 s | 0.70 s | 11.35 s | 0.70 s |
| "Scroll down" | 2.36 s | 0.80 s | 5.23 s | 0.80 s |
| "Open the text editor and type hello from Pilot" (first app start after a fresh login) | 7.13 s | 0.91 s | 20.0 s | 5.4 and 12.2 s |
| "Actually no, make it say goodbye instead" (needs the model) | 3.11 s | 2.66 s | 5.85 s | 4.83 s |

## Why 100 times faster is not possible

A 100 times speed-up of the old 2.4 to 7.1 s would need an action 24 to 71 ms after the last word.

**Instructions that need a model.** The fastest message that can be sent, a few words with no screenshot, no tools and a one-character answer, took 0.69 to 1.26 s once warm (4 replies, median 0.99 s). Pilot's instructions with a screenshot took 0.97 to 2.92 s to the first tool call (4 calls, median 2.02 s). So no change to Pilot can bring one below about 0.7 s with this model and connection, and at most about half of the present wait is left to remove. The network round trip alone was 63 ms at best and 243 ms on average to chatgpt.com.

**Instructions that need no model.** Matching takes under 0.1 ms and the action starts a few milliseconds later. What remains is waiting for the end of the sentence:

| Part | Time |
|---|---|
| Quiet needed before acting (`EARLY` in `ears.py`) | 180 ms |
| Microphone and recorder buffering, transcription, and sending the input | the rest, about 520 to 730 ms |

The quiet period alone is longer than the 24 to 71 ms target. It cannot go to zero, because a pause between two words looks the same as the end of a sentence until the next word arrives. A shorter one starts work on half-finished instructions.

The remaining 520 to 730 ms is not a proven minimum. A faster power profile or a streaming speech model could reduce it. GPT and Claude also differ by model, and the figures above are for GPT-6.1 Terra.
