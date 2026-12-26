"""Time Claude Code turns, with the options brains.py uses. Argument: a JSON plan; see run.sh.

Times are seconds after the message was written. "start" is message_start from the API, "tool" is when
the fake tool server got the call.
"""
import base64
import json
import os
import subprocess
import sys
import time

from shared import calls, here, image, prompt

plan = json.loads(sys.argv[1])
for number, t in enumerate(plan["threads"]):
    log = os.path.join(here, f"claude{number}.jsonl")
    shot = image(t.get("width", 1920), t.get("quality", 80))
    server = {"command": "/usr/bin/python3", "args": [os.path.join(here, "faketools.py")],
              "env": {"FAKE_LOG": log, "FAKE_IMG": shot}}
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC"))}
    env.update(ENABLE_TOOL_SEARCH="false", **t.get("env", {}))
    tools = t.get("tools", True)
    p = subprocess.Popen(
        ["claude", "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
         "--include-partial-messages", "--model", t["model"], "--effort", t.get("effort", "low"),
         "--no-session-persistence", "--setting-sources", "", "--tools", "", "--strict-mcp-config",
         "--mcp-config", json.dumps({"mcpServers": {"pilot": server} if tools else {}}),
         "--allowedTools", "mcp__pilot", "--permission-mode", "dontAsk",
         "--system-prompt", prompt(t.get("prompt", "full")), *t.get("args", [])],
        stdin=-1, stdout=-1, stderr=subprocess.DEVNULL, cwd=here, env=env, text=True)
    born = time.time()
    time.sleep(t.get("boot", 0))
    for k, turn in enumerate(t["turns"]):
        content = [{"type": "text", "text": turn["text"]}]
        if turn.get("image", True):
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                            "data": base64.b64encode(open(shot, "rb").read()).decode()}})
        time.sleep(turn.get("idle", 0))
        calls(log)
        begin = time.time()
        p.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n")
        p.stdin.flush()
        out = {"label": t["label"], "turn": k, "since_spawn": round(begin - born, 2), "starts": [], "blocks": []}
        for line in p.stdout:
            e = json.loads(line)
            at = round(time.time() - begin, 2)
            if e.get("type") == "system" and e.get("subtype") == "init":
                out["init"] = at
                out["tools"] = len(e.get("tools", []))
            elif e.get("type") == "stream_event":
                i = e["event"]
                if i["type"] == "message_start":
                    out["starts"].append(at)
                    u = i["message"]["usage"]
                    out.setdefault("usage", []).append([u.get("input_tokens"), u.get("cache_read_input_tokens"),
                                                        u.get("cache_creation_input_tokens")])
                elif i["type"] == "content_block_start":
                    out["blocks"].append([at, i["content_block"]["type"]])
                elif i["type"] == "content_block_delta" and i["delta"].get("type") == "text_delta":
                    out.setdefault("delta", at)
            elif e.get("type") == "result":
                out["done"] = at
                out["said"] = str(e.get("result"))[:100]
                out["cli_ms"] = [e.get("duration_ms"), e.get("duration_api_ms"), e.get("ttft_ms")]
                break
        got = calls(log)
        if got:
            out["tool"] = round(got[0]["at"] - begin, 2)
            out["calls"] = [[c["name"], c["args"]] for c in got][:3]
        print(json.dumps(out), flush=True)
    p.kill()
