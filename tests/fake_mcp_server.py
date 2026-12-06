"""Tiny MCP stdio server used by tests. Prints a stray log line first to test tolerance."""
import json
import sys

print("starting up (not json)", flush=True)
for line in sys.stdin:
    msg = json.loads(line)
    if msg.get("id") is None:
        continue
    if msg["method"] == "initialize":
        result = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "fake", "version": "0"}}
    elif msg["method"] == "tools/list":
        result = {"tools": [
            {"name": "read_note", "description": "Read one note by its id from the local notes store.",
             "inputSchema": {"type": "object", "properties": {"id": {"type": "string", "description": "Note id"}}, "required": ["id"]}},
            {"name": "do", "description": "", "inputSchema": {"type": "object", "properties": {"x": {}}}},
        ]}
    else:
        result = {}
    print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}), flush=True)
