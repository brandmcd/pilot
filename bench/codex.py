"""Time Codex turns. Argument: a JSON list of threads; see run.sh. Prints one JSON line per turn.

Times are seconds after turn/start was sent. "tool" is when the fake tool server got the call.
"""
import base64
import json
import os
import subprocess
import sys
import time

from brains import CodexBrain
from common import CODEX
from shared import calls, here, image, prompt

C = CODEX


def server(flags):
    off = [p for n in CodexBrain.OFF for p in ("--disable", n)]
    return subprocess.Popen([C, "app-server", "--listen", "stdio://", *off, *flags],
                            stdin=-1, stdout=-1, stderr=subprocess.DEVNULL, text=True, cwd=here)


def brief(item, mode):
    """For "raw": "text", the role, size and first words of each item the model saw or made."""
    if mode != "text":
        return []
    body = json.dumps(item.get("input") or item.get("output") or item.get("content") or item.get("tools") or item)
    return [item.get("role"), len(body), body[:plan.get("head", 90)]]


n = 0


def send(method, **params):
    global n
    n += 1
    p.stdin.write(json.dumps({"id": n, "method": method, "params": params}) + "\n")
    p.stdin.flush()
    return n


def ask(method, **params):
    i = send(method, **params)
    for line in p.stdout:
        m = json.loads(line)
        if m.get("id") == i and "method" not in m:
            if "error" in m:
                print(json.dumps({"error": m["error"], "method": method}), flush=True)
            return m.get("result")


def catalog(changes):
    """Codex's own model list with some fields changed, for -c model_catalog_json."""
    data = json.loads(subprocess.run([C, "debug", "models"], capture_output=True, text=True, cwd=here).stdout)
    for m in data["models"]:
        m.update(changes)
    path = os.path.join(here, "models.json")
    with open(path, "w") as f:
        json.dump(data, f)
    return ["-c", "model_catalog_json=" + json.dumps(path)]


plan = json.loads(sys.argv[1])
flags = plan.get("flags", [])
if plan.get("lean"):  # what brains.py does; "catalog": false leaves Codex in code mode
    flags = flags + [p for c in CodexBrain.LEAN for p in ("-c", c)]
    if plan.get("catalog", True):
        flags += CodexBrain(None).catalog()
p = server(flags)
born = time.time()
ask("initialize", clientInfo={"name": "pilot", "version": "1"}, capabilities={"experimentalApi": True})
p.stdin.write('{"method":"initialized"}\n')
p.stdin.flush()
models = ask("model/list", limit=100)["data"]
if plan.get("list"):
    for m in models:
        print(m["model"], [e["reasoningEffort"] for e in m["supportedReasoningEfforts"]],
              [t.get("id") for t in m.get("serviceTiers") or []])
print(json.dumps({"server_ready_s": round(time.time() - born, 2)}), flush=True)
for number, t in enumerate(plan["threads"]):
    log = os.path.join(here, f"calls{number}.jsonl")
    shot = image(t.get("width", 1920), t.get("quality", 80))
    env = {"FAKE_LOG": log, **({"FAKE_IMG": shot} if t.get("result_image", True) else {})}
    config = {"mcp_servers": {"pilot": {"command": "/usr/bin/python3", "args": [os.path.join(here, "faketools.py")],
                                        "env": env, "default_tools_approval_mode": "approve"}}} if t.get(
        "tools", True) else {}
    config.update(t.get("config", {}))
    if plan.get("lean"):
        config.setdefault("mcp_servers", {}).update(CodexBrain(None).others())
    begin = time.time()
    thread = ask("thread/start", cwd=here, model=t["model"], baseInstructions=prompt(t.get("prompt", "full")),
                 approvalPolicy="never", sandbox="read-only", ephemeral=True, config=config,
                 experimentalRawEvents=True, **t.get("start", {}))
    if not thread:
        continue
    started = round(time.time() - begin, 2)
    time.sleep(t.get("idle", 0))
    for k, turn in enumerate(t["turns"]):
        inp = [{"type": "text", "text": turn["text"]}]
        if turn.get("image", True):
            if t.get("local"):
                inp.append({"type": "localImage", "path": shot})
            else:
                data = base64.b64encode(open(shot, "rb").read()).decode()
                inp.append({"type": "image", "url": "data:image/jpeg;base64," + data})
        calls(log)
        time.sleep(turn.get("idle", 0))
        extra = {"serviceTier": t["tier"]} if t.get("tier") else {}
        begin = time.time()
        send("turn/start", threadId=thread["thread"]["id"], model=t["model"], effort=t.get("effort", "low"),
             input=inp, **extra)
        out = {"label": t["label"], "turn": k, "thread_start": started}
        tokens, raw = [], []
        for line in p.stdout:
            m = json.loads(line)
            at = round(time.time() - begin, 2)
            method, data = m.get("method"), m.get("params") or {}
            if "error" in m or method == "error":
                out["error"] = json.dumps(m)[:300]
                if method is None:
                    break
            if method == "turn/started":
                out["started"] = at
            elif method == "item/started":
                kind = data["item"]["type"]
                if kind not in ("userMessage", "reasoning"):
                    out.setdefault("item", at)
            elif method == "item/agentMessage/delta":
                out.setdefault("delta", at)
                out["said"] = (out.get("said", "") + data["delta"])[:80]
            elif method == "rawResponseItem/completed":
                i = data["item"]
                raw.append([at, i.get("type"), i.get("name"), *brief(i, plan.get("raw"))])
            elif method == "thread/tokenUsage/updated":
                u = data["tokenUsage"]["last"]
                tokens.append([u["inputTokens"], u["cachedInputTokens"], u["outputTokens"],
                               u["reasoningOutputTokens"]])
            elif method == "turn/completed":
                out["done"] = at
                break
        got = calls(log)
        if got:
            out["tool"] = round(got[0]["at"] - begin, 2)
            out["calls"] = [[c["name"], c["args"]] for c in got][:3]
        out["tokens"] = tokens
        if plan.get("raw"):
            out["raw"] = raw
        print(json.dumps(out), flush=True)
p.terminate()
