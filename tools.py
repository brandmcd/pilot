"""MCP server (stdio) that gives Claude Pilot's tools. Each call is passed to the running app."""
import json
import os
import socket
import sys
import threading

SOCK = os.environ["PILOT_SOCK"]
STR = {"type": "string"}
NUM = {"type": "number"}


def tool(name, description, required=(), **props):
    return {"name": name, "description": description,
            "inputSchema": {"type": "object", "properties": props, "required": list(required)}}


TOOLS = [
    tool("look", "Return a fresh screenshot."),
    tool("act", "Run actions in order, wait for the screen to settle, and return the new screenshot. "
         "Batch steps you are sure of, for example "
         "[[\"click\",\"400\",\"300\"],[\"type\",\"hello\"],[\"key\",\"enter\"]]. Actions: move X Y | "
         "click X Y [left|right|middle [COUNT]] | drag X1 Y1 X2 Y2 | key ctrl+l | type TEXT (a newline "
         "presses Enter) | scroll STEPS (positive is down, at the pointer) | wait SECONDS. "
         "Coordinates are screenshot pixels.", ["actions"],
         actions={"type": "array", "minItems": 1,
                  "items": {"type": "array", "minItems": 1, "items": STR}}),
    tool("open", "Open an installed app by name, or an http(s) address in the browser, and return the new "
         "screenshot. Faster than clicking through menus.", ["target"], target=STR),
    tool("point", "Draw a ring with a short label on the screen for a few seconds, to show Brandon where "
         "something is without clicking it.", ["x", "y"], x=NUM, y=NUM, label=STR),
    tool("confirm", "Ask Brandon to approve one exact action. He must click Allow. Required immediately "
         "before sending, posting, buying, deleting, or submitting anything. State the full detail: the "
         "recipient and the complete text, or the item and price, or what is deleted.", ["action"], action=STR),
]


def run(name, args):
    with socket.socket(socket.AF_UNIX) as s, s.makefile("rwb") as f:
        s.connect(SOCK)
        f.write(json.dumps({"tool": name, "args": args, "session": os.environ["PILOT_SESSION"]}).encode() + b"\n")
        f.flush()
        return {"content": json.loads(f.readline())}


def answer(method, params):
    if method == "initialize":
        return {"protocolVersion": params.get("protocolVersion", "2025-06-18"),
                "capabilities": {"tools": {}}, "serverInfo": {"name": "pilot", "version": "1"}}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        try:
            return run(params["name"], params.get("arguments") or {})
        except Exception as e:
            return {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True}
    return {} if method == "ping" else None


def handle(message):
    result = answer(message["method"], message.get("params") or {})
    body = {"result": result} if result is not None else {
        "error": {"code": -32601, "message": "method not found"}}
    with output:
        print(json.dumps({"jsonrpc": "2.0", "id": message["id"], **body}), flush=True)


output = threading.Lock()
for line in sys.stdin:
    message = json.loads(line)
    if "id" in message and "method" in message:
        threading.Thread(target=handle, args=(message,), daemon=True).start()
