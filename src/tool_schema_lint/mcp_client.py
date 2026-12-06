"""Fetch tool definitions from a running MCP server over stdio (initialize + tools/list)."""

from __future__ import annotations

import json
import os
import queue
import threading
import time
import shlex
import subprocess
import tempfile
from typing import Any

from . import __version__


class McpError(Exception):
    pass


def fetch_tools(command: str, timeout: float = 20.0) -> dict[str, Any]:
    """Start ``command`` as an MCP stdio server, ask for its tools, and return the ``tools/list`` result."""
    if os.name == "nt":  # keep Windows backslashes; drop surrounding quotes
        argv = [a[1:-1] if len(a) > 1 and a[0] == a[-1] and a[0] in "\"'" else a for a in shlex.split(command, posix=False)]
    else:
        argv = shlex.split(command)
    if not argv:
        raise McpError("empty --mcp command")
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "llm-tool-schema-lint", "version": __version__}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    ]
    errlog = tempfile.TemporaryFile(mode="w+")  # a file, not a pipe, so a chatty server cannot block on stderr
    try:
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errlog, text=True)
    except OSError as exc:
        errlog.close()
        raise McpError(f"could not start {argv[0]!r}: {exc}") from exc
    try:
        assert proc.stdin and proc.stdout
        for m in msgs:
            proc.stdin.write(json.dumps(m) + "\n")
        proc.stdin.flush()
        lines: queue.Queue = queue.Queue()

        def pump() -> None:  # a reader thread avoids select() vs. buffered-readline pitfalls, and works on Windows
            for raw in proc.stdout:  # type: ignore[union-attr]
                lines.put(raw)
            lines.put(None)

        threading.Thread(target=pump, daemon=True).start()
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            try:
                if remaining <= 0:
                    raise queue.Empty
                line = lines.get(timeout=remaining)
            except queue.Empty:
                raise McpError(f"timed out after {timeout:g}s waiting for tools/list") from None
            if line is None:
                proc.wait(timeout=3)
                errlog.seek(0)
                err = errlog.read()
                raise McpError("server exited before answering tools/list" + (f": {err.strip()[:300]}" if err.strip() else ""))
            try:
                msg = json.loads(line)
            except ValueError:
                continue  # tolerate stray log lines
            if isinstance(msg, dict) and msg.get("id") == 2:
                if "error" in msg:
                    raise McpError(f"tools/list failed: {msg['error']}")
                result = msg.get("result")
                if not isinstance(result, dict) or not isinstance(result.get("tools"), list):
                    raise McpError("tools/list returned no 'tools' list")
                return result
    finally:
        try:
            proc.stdin.close()  # type: ignore[union-attr]
        except OSError:
            pass
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        if proc.stdout:
            proc.stdout.close()
        errlog.close()
