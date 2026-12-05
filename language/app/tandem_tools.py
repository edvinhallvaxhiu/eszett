"""Tandem's tools for its teacher: a stdio MCP server that the teacher's Claude Code process starts (agentic.py writes
its --mcp-config). It holds no logic of its own: the tool list and every call go to the app's own server over
localhost (POST /api/de/ag/tool, with the server's secret), which checks and applies them for this learner's profile
and answers with one short line, the tool's result (an error result when the app refused it, with why).

MCP over stdio: JSON-RPC 2.0, one message per line. Handled: initialize (answering with the protocol version the client
asks for), notifications (no answer), ping, tools/list and tools/call; anything else is "method not found".

Environment (from the config file the app writes): TANDEM_URL (the app's server, e.g. http://127.0.0.1:8766),
TANDEM_PROFILE (the learner's profile id) and TANDEM_SECRET.

Python standard library only; started as `python3 tandem_tools.py`.
"""

import json
import os
import sys
import urllib.error
import urllib.request

PROTOCOL = "2025-06-18"  # (answered when the client names none; otherwise its own version is echoed)
TIMEOUT = 120  # seconds a call may take (a card whose photo is checked by the server answers at once; nothing waits on Claude)


def _post(body):
    """The app's answer to one request: a dict, or {"error": why} when it can't be reached or refused the request."""
    url = os.environ.get("TANDEM_URL", "").rstrip("/") + "/api/de/ag/tool"
    data = json.dumps({**body, "profile": os.environ.get("TANDEM_PROFILE")}).encode()
    req = urllib.request.Request(url, data=data, method="POST", headers={
        "Content-Type": "application/json", "X-Tandem-Secret": os.environ.get("TANDEM_SECRET", "")})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        try:
            return {"error": json.loads(e.read().decode("utf-8")).get("error") or f"HTTP {e.code}"}
        except ValueError:
            return {"error": f"HTTP {e.code}"}
    except (OSError, ValueError) as e:
        return {"error": f"The app couldn't be reached ({e})."}


def _answer(msg):
    """The reply to one JSON-RPC message, or None for a notification."""
    method, mid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
    if mid is None:  # (notifications/initialized and the like)
        return None
    if method == "initialize":
        return {"protocolVersion": params.get("protocolVersion") or PROTOCOL, "capabilities": {"tools": {}},
                "serverInfo": {"name": "tandem", "version": "1"}}
    if method == "ping":
        return {}
    if method == "tools/list":
        out = _post({"list": True})
        return {"tools": out.get("tools") or []}
    if method == "tools/call":
        out = _post({"name": params.get("name"), "input": params.get("arguments") or {}})
        if "error" in out and "text" not in out:
            return {"content": [{"type": "text", "text": str(out["error"])}], "isError": True}
        return {"content": [{"type": "text", "text": str(out.get("text") or "")}], "isError": bool(out.get("isError"))}
    raise LookupError(method)


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            if not isinstance(msg, dict):
                continue
            try:
                result = _answer(msg)
                if result is None:
                    continue
                reply = {"jsonrpc": "2.0", "id": msg.get("id"), "result": result}
            except LookupError as e:
                reply = {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32601, "message": f"Method not found: {e}"}}
            except Exception as e:  # (never down: the call fails, the server stays)
                reply = {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32603, "message": f"{type(e).__name__}: {e}"}}
        sys.stdout.write(json.dumps(reply) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
