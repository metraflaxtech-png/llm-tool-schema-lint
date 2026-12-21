"""Load tool definitions in OpenAI, Anthropic, or MCP shape, and lint them."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .validate import JSON_TYPES, resolve_local_ref, validate, _UNRESOLVED

NAME_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
VAGUE_NAMES = {"run", "do", "process", "handle", "execute", "tool", "helper", "action", "call", "function", "util", "misc", "data", "go"}
MAX_TOOL_DESCRIPTION_LENGTH = 1024
MAX_PROPERTY_DESCRIPTION_LENGTH = 300
TYPELESS_OK = {"enum", "const", "anyOf", "oneOf", "allOf", "$ref", "not"}


RULE_CODES = {f"TSL{i:03d}" for i in range(1, 21)}


class LoadError(Exception):
    """The input is not a recognizable tool definition document."""


@dataclass(frozen=True)
class Tool:
    name: str
    description: Any
    schema: Any
    fmt: str           # "openai" | "anthropic" | "mcp" | "openai-legacy"
    location: str      # JSON pointer of the tool in the input document
    strict: bool = False


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str      # "error" | "warning"
    tool: str
    path: str          # JSON-pointer-ish location inside the tool schema ("" = the tool itself)
    message: str

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "severity": self.severity, "tool": self.tool, "path": self.path, "message": self.message}


def _one(obj: Any, loc: str) -> Tool | None:
    if not isinstance(obj, dict):
        return None
    if obj.get("type") == "function" and isinstance(obj.get("function"), dict):
        fn = obj["function"]
        return Tool(str(fn.get("name", "")), fn.get("description"), fn.get("parameters", {"type": "object", "properties": {}}), "openai", loc, bool(fn.get("strict")))
    if "name" in obj and "input_schema" in obj:
        return Tool(str(obj["name"]), obj.get("description"), obj["input_schema"], "anthropic", loc)
    if "name" in obj and "inputSchema" in obj:
        return Tool(str(obj["name"]), obj.get("description"), obj["inputSchema"], "mcp", loc)
    if "name" in obj and "parameters" in obj:
        return Tool(str(obj["name"]), obj.get("description"), obj["parameters"], "openai-legacy", loc, bool(obj.get("strict")))
    return None


def load_tools(doc: Any) -> list[Tool]:
    """Accept a single tool, a list of tools, ``{"tools": [...]}``, ``{"functions": [...]}``, or an MCP ``tools/list`` response."""
    if isinstance(doc, dict) and isinstance(doc.get("result"), dict) and "tools" in doc["result"]:
        return load_tools(doc["result"])
    if isinstance(doc, dict):
        for key in ("tools", "functions"):
            if isinstance(doc.get(key), list):
                tools = [_one(t, f"/{key}/{i}") for i, t in enumerate(doc[key])]
                bad = [i for i, t in enumerate(tools) if t is None]
                if bad:
                    raise LoadError(f"/{key}/{bad[0]} is not a recognizable tool definition")
                return [t for t in tools if t]
        single = _one(doc, "")
        if single:
            return [single]
    if isinstance(doc, list):
        tools = [_one(t, f"/{i}") for i, t in enumerate(doc)]
        bad = [i for i, t in enumerate(tools) if t is None]
        if bad:
            raise LoadError(f"/{bad[0]} is not a recognizable tool definition")
        return [t for t in tools if t]
    raise LoadError("expected a tool, a list of tools, or an object with a 'tools' list (OpenAI, Anthropic, or MCP format)")


def _norm(name: str) -> str:
    return re.sub(r"[_\-\s]", "", name).lower()


def _walk(schema: Any, path: str, tool: str, out: list[Finding], strict: bool, depth: int = 0, branch: bool = False, root: Any | None = None) -> None:
    """Recursively lint a schema node. ``branch`` marks anyOf/oneOf/allOf members, which need no own description."""
    if not isinstance(schema, dict):
        if not isinstance(schema, bool):
            out.append(Finding("TSL009", "error", tool, path, f"schema must be an object, got {type(schema).__name__}"))
        return
    if root is None:
        root = schema
    if "$ref" in schema:
        ref = schema["$ref"]
        if resolve_local_ref(root, ref) is _UNRESOLVED:
            out.append(Finding("TSL017", "error", tool, path, f"$ref {ref!r} does not resolve (only local #/$defs/... and #/definitions/... are supported)"))
    t = schema.get("type")
    types = t if isinstance(t, list) else ([t] if t is not None else [])
    for x in types:
        if x not in JSON_TYPES:
            out.append(Finding("TSL009", "error", tool, path, f"unknown type {x!r} (valid: {', '.join(sorted(JSON_TYPES))})"))
    if not types and depth > 0 and not branch and not (TYPELESS_OK & schema.keys()):
        out.append(Finding("TSL008", "warning", tool, path, "property has no 'type'; models guess the shape"))
    if depth > 0 and not branch and not schema.get("description") and "$ref" not in schema:
        out.append(Finding("TSL007", "warning", tool, path, "property has no description; models rely on it to fill the value"))
    if "enum" in schema:
        enum = schema["enum"]
        if not isinstance(enum, list) or not enum:
            out.append(Finding("TSL011", "error", tool, path, "enum must be a non-empty array"))
        elif len({repr(v) for v in enum}) != len(enum):
            out.append(Finding("TSL011", "warning", tool, path, "enum has duplicate values"))
    if "default" in schema:
        try:
            problems = validate(schema["default"], schema)
        except TypeError:
            problems = ["schema contains an invalid constraint"]
        if problems:
            out.append(Finding("TSL019", "error", tool, f"{path}/default", f"default does not match the schema: {problems[0]}"))
    if isinstance(schema.get("pattern"), str):
        try:
            re.compile(schema["pattern"])
        except re.error as exc:
            out.append(Finding("TSL016", "error", tool, path, f"invalid regex pattern: {exc}"))
    if "array" in types:
        if "items" not in schema:
            out.append(Finding("TSL010", "warning", tool, path, "array has no 'items' schema"))
        else:
            _walk(schema["items"], f"{path}/items", tool, out, strict, depth + 1, branch=True, root=root)
    props = schema.get("properties")
    if "object" in types or props is not None:
        if props is not None and not isinstance(props, dict):
            out.append(Finding("TSL009", "error", tool, path, "'properties' must be an object"))
            props = {}
        props = props or {}
        if depth > 0 and not props and "additionalProperties" not in schema:
            out.append(Finding("TSL013", "warning", tool, path, "object with no properties; describe the expected keys or set additionalProperties"))
        required = schema.get("required", [])
        if not isinstance(required, list):
            out.append(Finding("TSL006", "error", tool, path, "'required' must be an array"))
            required = []
        for r in required:
            if r not in props:
                out.append(Finding("TSL006", "error", tool, path, f"required property {r!r} is not defined in properties"))
        if len(set(map(str, required))) != len(required):
            out.append(Finding("TSL006", "warning", tool, path, "'required' lists a property twice"))
        if strict:
            missing = [p for p in props if p not in required]
            if missing:
                out.append(Finding("TSL014", "error", tool, path, f"strict mode: every property must be required (missing: {', '.join(missing)}); use a 'null' type for optional ones"))
            if schema.get("additionalProperties") is not False:
                out.append(Finding("TSL014", "error", tool, path, "strict mode: objects must set additionalProperties: false"))
        extra = schema.get("additionalProperties")
        if isinstance(extra, dict):
            _walk(extra, f"{path}/additionalProperties", tool, out, strict, depth + 1, branch=True, root=root)
        for key, sub in props.items():
            property_path = f"{path}/properties/{key}"
            desc = sub.get("description") if isinstance(sub, dict) else None
            if isinstance(desc, str) and len(desc) > MAX_PROPERTY_DESCRIPTION_LENGTH:
                out.append(Finding("TSL018", "warning", tool, property_path,
                                   f"property description is {len(desc)} chars; keep it at or below {MAX_PROPERTY_DESCRIPTION_LENGTH}"))
            _walk(sub, property_path, tool, out, strict, depth + 1, root=root)
    for key in ("anyOf", "oneOf", "allOf"):
        if isinstance(schema.get(key), list):
            for i, sub in enumerate(schema[key]):
                _walk(sub, f"{path}/{key}/{i}", tool, out, strict, depth + 1, branch=True, root=root)
    if depth == 0:
        for bucket in ("$defs", "definitions"):
            defs = schema.get(bucket)
            if isinstance(defs, dict):
                for key, sub in defs.items():
                    _walk(sub, f"{path}/{bucket}/{key}", tool, out, strict, depth + 1, root=root)


def lint_tool(tool: Tool) -> list[Finding]:
    out: list[Finding] = []
    n = tool.name or "(unnamed)"
    if not NAME_RE.match(tool.name):
        out.append(Finding("TSL001", "error", n, "", "name must match ^[a-zA-Z0-9_-]{1,64}$ (OpenAI and Anthropic reject other names)"))
    elif tool.name.lower() in VAGUE_NAMES:
        out.append(Finding("TSL012", "warning", n, "", f"name {tool.name!r} is too generic; use verb_noun like search_issues"))
    desc = tool.description
    if not isinstance(desc, str) or not desc.strip():
        out.append(Finding("TSL003", "error", n, "", "tool has no description; the model cannot tell when to call it"))
    elif len(desc.strip()) < 20:
        out.append(Finding("TSL004", "warning", n, "", f"description is very short ({len(desc.strip())} chars); say what it does and when to use it"))
    elif len(desc) > MAX_TOOL_DESCRIPTION_LENGTH:
        out.append(Finding("TSL018", "warning", n, "",
                           f"tool description is {len(desc)} chars; keep it at or below {MAX_TOOL_DESCRIPTION_LENGTH}"))
    schema = tool.schema
    if not isinstance(schema, dict) or schema.get("type") != "object":
        out.append(Finding("TSL005", "error", n, "", "parameters schema must be an object with \"type\": \"object\""))
    if isinstance(schema, dict):
        _walk(schema, "", n, out, tool.strict)
        examples = schema.get("examples")
        if examples is not None:
            if not isinstance(examples, list):
                out.append(Finding("TSL020", "error", n, "/examples", "'examples' must be an array of example argument objects"))
            else:
                for i, ex in enumerate(examples):
                    for err in validate(ex, schema):
                        out.append(Finding("TSL020", "error", n, f"/examples/{i}", f"example does not match the schema: {err}"))
    return out


def ignore_codes(codes: list[str]) -> set[str]:
    """Validate explicit suppressions; never silently accept a misspelled rule."""
    normalized = {code.upper() for code in codes}
    unknown = normalized - RULE_CODES
    if unknown or not normalized:
        raise LoadError("unknown ignore code: " + (", ".join(sorted(unknown)) or "(empty)"))
    return normalized


def _inline_ignores(schema: Any, path: str = ""):
    """Only read directives on schema nodes, never inside examples or defaults."""
    if not isinstance(schema, dict):
        return
    comment = schema.get("$comment")
    if isinstance(comment, str):
        words = comment.split()
        if words[:1] == ["tsl-ignore"]:
            yield path, ignore_codes(words[1:])
    for group in ("properties", "$defs", "definitions"):
        children = schema.get(group)
        if isinstance(children, dict):
            for key, sub in children.items():
                yield from _inline_ignores(sub, f"{path}/{group}/{key}")
    for key in ("items", "additionalProperties"):
        yield from _inline_ignores(schema.get(key), f"{path}/{key}")
    for key in ("anyOf", "oneOf", "allOf"):
        branches = schema.get(key)
        if isinstance(branches, list):
            for i, sub in enumerate(branches):
                yield from _inline_ignores(sub, f"{path}/{key}/{i}")


def lint_tools(tools: list[Tool], disable: set[str] | None = None) -> list[Finding]:
    """Lint a set of tools, including cross-tool checks (duplicates, near-duplicate names)."""
    out: list[Finding] = []
    seen: dict[str, str] = {}
    normed: dict[str, str] = {}
    for tool in tools:
        scopes = list(_inline_ignores(tool.schema))
        out.extend(f for f in lint_tool(tool) if not any(
            f.code in codes and (not path or f.path == path or f.path.startswith(path + "/"))
            for path, codes in scopes
        ))
        if tool.name in seen:
            out.append(Finding("TSL002", "error", tool.name, tool.location, f"duplicate tool name (also at {seen[tool.name] or '/'})"))
        else:
            seen[tool.name] = tool.location
            if not NAME_RE.match(tool.name):
                continue  # already an error; do not use it as a similarity anchor
            key = _norm(tool.name)
            if key in normed and normed[key] != tool.name:
                out.append(Finding("TSL015", "warning", tool.name, "", f"name is confusingly similar to {normed[key]!r}"))
            normed.setdefault(key, tool.name)
    disable = disable or set()
    return [f for f in out if f.code not in disable]
