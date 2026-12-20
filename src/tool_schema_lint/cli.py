"""Command line for llm-tool-schema-lint."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .lint import Finding, LoadError, lint_tools, load_tools
from .mcp_client import McpError, fetch_tools


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="llm-tool-schema-lint", description="Lint LLM function-calling / tool-use / MCP tool schemas (OpenAI, Anthropic, MCP formats).")
    p.add_argument("files", nargs="*", help="JSON or YAML files with tool definitions ('-' for JSON on stdin)")
    p.add_argument("--mcp", metavar="COMMAND", help="Lint the tools of an MCP stdio server, e.g. --mcp 'npx -y @modelcontextprotocol/server-everything'")
    p.add_argument("--timeout", type=float, default=20.0, help="Seconds to wait for an MCP server (default 20)")
    p.add_argument("--format", choices=["text", "json", "github"], default="text")
    p.add_argument("--strict", action="store_true", help="Exit 1 on warnings too")
    p.add_argument("--disable", default="", help="Comma-separated rule codes to skip, e.g. TSL007,TSL012")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def _github_escape(value: str, *, property_value: bool = False) -> str:
    value = value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    if property_value:
        value = value.replace(":", "%3A").replace(",", "%2C")
    return value


def _load_document(filename: str, text: str) -> object:
    if Path(filename).suffix.lower() in {".yaml", ".yml"}:
        try:
            import yaml
        except ImportError as exc:
            raise LoadError(
                f"{filename}: YAML input requires the yaml extra: pip install 'llm-tool-schema-lint[yaml]'"
            ) from exc
        try:
            return yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise LoadError(f"{filename}: invalid YAML: {exc}") from exc
    try:
        return json.loads(text)
    except ValueError as exc:
        raise LoadError(f"{filename}: invalid JSON: {exc}") from exc


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.files and not args.mcp:
        print("error: give one or more JSON or YAML files, '-' for JSON on stdin, or --mcp COMMAND", file=sys.stderr)
        return 2
    disable = {c.strip().upper() for c in args.disable.split(",") if c.strip()}
    results: list[tuple[str, str | None, int, list[Finding]]] = []
    sources: list[tuple[str, str | None, object]] = []
    try:
        for f in args.files:
            text = sys.stdin.read() if f == "-" else Path(f).read_text(encoding="utf-8")
            sources.append((f, None if f == "-" else f, _load_document(f, text)))
        if args.mcp:
            sources.append((f"mcp:{Path(args.mcp.split()[0]).name}", None, fetch_tools(args.mcp, args.timeout)))
        for label, file_path, doc in sources:
            try:
                tools = load_tools(doc)
            except LoadError as exc:
                raise LoadError(f"{label}: {exc}") from exc
            results.append((label, file_path, len(tools), lint_tools(tools, disable)))
    except (LoadError, McpError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    all_findings = [f for _, _, _, fs in results for f in fs]
    errors = sum(f.severity == "error" for f in all_findings)
    warnings = len(all_findings) - errors
    if args.format == "json":
        print(json.dumps({"sources": [{"source": s, "tools": n, "findings": [f.as_dict() for f in fs]} for s, _, n, fs in results],
                          "errors": errors, "warnings": warnings}, indent=2))
    else:
        for label, file_path, _, fs in results:
            for f in fs:
                where = f"{f.tool}{f.path}" if f.path else f.tool
                if args.format == "github":
                    properties = f"title={f.code}"
                    if file_path is not None:
                        properties += f",file={_github_escape(file_path, property_value=True)}"
                    message = _github_escape(f"{where}: {f.message}")
                    print(f"::{f.severity} {properties}::{message}")
                else:
                    print(f"{label}: {where}: {f.severity} {f.code} {f.message}")
        total = sum(n for _, _, n, _ in results)
        print(f"{total} tool(s) checked: {errors} error(s), {warnings} warning(s)")
    return 1 if errors or (args.strict and warnings) else 0
