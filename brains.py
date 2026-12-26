"""The models: Claude through Claude Code, and GPT through Codex."""
import base64
import json
import os
import secrets
import subprocess
import threading
from pathlib import Path

from common import CODEX, HOME, MODELS, SOCK, log, text


class Brain:
    """One long-lived Claude Code process, so later instructions skip its start-up time."""

    def __init__(self, app):
        self.app = app
        self.p = None
        self.session = None
        self.images = 0
        self.fresh = True  # nothing has been said in this conversation yet

    def begin(self):
        """Clear the last conversation and return the work folder and the tools for a new one."""
        self.quit()
        self.images, self.fresh = 0, True
        self.session = secrets.token_hex(16)
        work = HOME / "empty"
        work.mkdir(exist_ok=True)
        return work, {"command": "/usr/bin/python3", "args": [str(HOME / "tools.py")],
                      "env": {"PILOT_SOCK": SOCK, "PILOT_SESSION": self.session}}

    def start(self):
        work, tools = self.begin()
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC"))}
        env.update(ENABLE_TOOL_SEARCH="false", MCP_TOOL_TIMEOUT="600000",
                   PATH=f"{Path.home()}/.local/bin:{env.get('PATH', '/usr/bin:/bin')}")
        self.p = subprocess.Popen(
            ["claude", "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
             "--include-partial-messages", "--model", self.app.model, "--effort", "low",
             "--no-session-persistence", "--setting-sources", "", "--tools", "", "--strict-mcp-config",
             "--mcp-config", json.dumps({"mcpServers": {"pilot": tools}}), "--allowedTools", "mcp__pilot", "--permission-mode", "dontAsk",
             "--system-prompt", self.app.prompt],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=work, env=env, text=True)
        threading.Thread(target=self.read, args=(self.p,), daemon=True).start()

    def send(self, p, words, jpeg):
        content = [text(words), {"type": "image", "source": {
            "type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(jpeg).decode()}}]
        message = {"type": "user", "message": {"role": "user", "content": content}}
        p.stdin.write(json.dumps(message) + "\n")
        p.stdin.flush()

    def read(self, p):
        said = ""
        for line in p.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            with self.app.state:
                if p is not self.p:
                    return
                kind = event.get("type")
                if kind == "stream_event":
                    inner = event["event"]
                    if inner["type"] == "message_start":
                        said = ""
                    elif inner["type"] == "content_block_delta" and inner["delta"].get("type") == "text_delta":
                        said += inner["delta"]["text"]
                        self.app.saying(said)
                elif kind == "result":
                    bad = event.get("is_error")
                    if bad:
                        log("claude error", event.get("subtype"))
                    self.app.finished(event.get("result") or ("Claude reported an error." if bad else ""))
        with self.app.state:
            if p is self.p:
                log("claude exited", p.poll())
                self.quit()
                self.app.finished("Claude Code closed. Check that it is signed in on this laptop.")

    def quit(self):
        self.session = None
        p, self.p = self.p, None
        if p and p.poll() is None:
            p.terminate()
            threading.Timer(2, p.kill).start()


class CodexBrain(Brain):
    """The same for GPT models, through Codex's app server. Its shell, browser and plugins are off."""

    OFF = ("shell_tool", "unified_exec", "apps", "plugins", "browser_use", "browser_use_external", "computer_use",
           "image_generation", "multi_agent", "memories", "hooks", "goals")

    def start(self):
        work, tools = self.begin()
        off = [part for name in self.OFF for part in ("--disable", name)]
        self.p = p = subprocess.Popen([CODEX, "app-server", "--listen", "stdio://", "-c", "mcp_servers={}", *off],
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                      cwd=work, text=True)
        self.thread = None
        self.ready = threading.Event()
        threading.Thread(target=self.read, args=(p, self.ready), daemon=True).start()
        self.call(p, "initialize", clientInfo={"name": "pilot", "version": "1"},
                  capabilities={"experimentalApi": True})
        self.call(p, "initialized")
        self.call(p, "model/list", limit=100)
        self.call(p, "thread/start", cwd=str(work), model=self.app.model, baseInstructions=self.app.prompt,
                  approvalPolicy="never", sandbox="read-only", ephemeral=True,
                  config={"mcp_servers": {"pilot": {**tools, "tool_timeout_sec": 600,
                                                    "default_tools_approval_mode": "approve"}}})

    def call(self, p, method, **params):
        # The method name doubles as the request id, since each is sent once at a time.
        message = {"method": method, "params": params}
        if method != "initialized":
            message["id"] = method
        p.stdin.write(json.dumps(message) + "\n")
        p.stdin.flush()

    def send(self, p, words, jpeg):
        if not self.ready.wait(20) or not self.thread:
            raise RuntimeError("Codex did not start. Check that the ChatGPT app is signed in.")
        image = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
        self.call(p, "turn/start", threadId=self.thread, model=self.app.model, effort="low", serviceTier="priority",
                  input=[{"type": "text", "text": words}, {"type": "image", "url": image}])

    def read(self, p, ready):
        said = problem = ""
        for line in p.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            with self.app.state:
                if p is not self.p:
                    return
                method, data = event.get("method"), event.get("params") or {}
                if method is None and event.get("id") == "model/list" and "result" in event:
                    for m in event["result"]["data"]:
                        MODELS[m["model"]] = m["displayName"]
                elif method is None and event.get("id") == "thread/start":
                    self.thread = event.get("result", {}).get("thread", {}).get("id")
                    ready.set()
                elif method is None and "error" in event:
                    log("codex error", event["id"])
                    if event["id"] == "turn/start":
                        self.app.finished("Codex refused: " + event["error"]["message"][:200])
                elif method == "item/started" and data["item"]["type"] == "agentMessage":
                    said = ""
                elif method == "item/agentMessage/delta":
                    said += data["delta"]
                    self.app.saying(said)
                elif method == "error":
                    problem = data.get("error", {}).get("message", "")
                elif method == "turn/completed":
                    if data["turn"]["status"] == "completed":
                        problem = ""
                    self.app.finished("Codex reported a problem: " + problem[:200] if problem else said)
                    said = problem = ""
        ready.set()
        with self.app.state:
            if p is self.p:
                log("codex exited", p.poll())
                self.quit()
                self.app.finished("Codex closed. Check that the ChatGPT app is signed in.")
