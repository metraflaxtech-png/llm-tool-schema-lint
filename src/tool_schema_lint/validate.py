"""A small JSON Schema validator covering the keywords tool schemas actually use.

Supported: type (incl. lists), properties, required, additionalProperties (bool or schema),
items, enum, const, minimum, maximum, exclusiveMinimum, exclusiveMaximum, minLength,
maxLength, pattern, minItems, maxItems, anyOf, oneOf, allOf. Unknown keywords are ignored.
"""

from __future__ import annotations

import re
from typing import Any

JSON_TYPES = {"object", "array", "string", "number", "integer", "boolean", "null"}
MAX_REF_DEPTH = 32
_UNRESOLVED = object()


def resolve_local_ref(root: Any, ref: Any) -> Any:
    """Resolve ``#/$defs/Name`` or ``#/definitions/Name`` against *root*.

    Returns ``_UNRESOLVED`` for missing, non-local, or malformed refs.
    """
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return _UNRESOLVED
    node: Any = root
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(node, dict) or part not in node:
            return _UNRESOLVED
        node = node[part]
    return node


def _is_type(value: Any, t: str) -> bool:
    if t == "object":
        return isinstance(value, dict)
    if t == "array":
        return isinstance(value, list)
    if t == "string":
        return isinstance(value, str)
    if t == "boolean":
        return isinstance(value, bool)
    if t == "null":
        return value is None
    if t == "integer":
        return isinstance(value, int) and not isinstance(value, bool) or (isinstance(value, float) and value.is_integer())
    if t == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return True


def validate(value: Any, schema: Any, path: str = "$", *, root: Any | None = None, depth: int = 0) -> list[str]:
    """Return a list of human-readable errors (empty when ``value`` matches ``schema``)."""
    if schema is False:
        return [f"{path}: no value allowed"]
    if not isinstance(schema, dict):
        return []
    if root is None:
        root = schema
    if "$ref" in schema:
        if depth >= MAX_REF_DEPTH:
            return []
        resolved = resolve_local_ref(root, schema["$ref"])
        if resolved is _UNRESOLVED:
            return [f"{path}: unresolvable $ref {schema['$ref']!r}"]
        return validate(value, resolved, path, root=root, depth=depth + 1)
    errors: list[str] = []
    t = schema.get("type")
    if t is not None:
        types = t if isinstance(t, list) else [t]
        if not any(_is_type(value, x) for x in types):
            return [f"{path}: expected {' or '.join(map(str, types))}, got {type(value).__name__}"]
    if "enum" in schema and isinstance(schema["enum"], list) and value not in schema["enum"]:
        errors.append(f"{path}: {value!r} is not one of {schema['enum']!r}")
    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: must equal {schema['const']!r}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: {value} < minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: {value} > maximum {schema['maximum']}")
        if isinstance(schema.get("exclusiveMinimum"), (int, float)) and value <= schema["exclusiveMinimum"]:
            errors.append(f"{path}: {value} <= exclusiveMinimum {schema['exclusiveMinimum']}")
        if isinstance(schema.get("exclusiveMaximum"), (int, float)) and value >= schema["exclusiveMaximum"]:
            errors.append(f"{path}: {value} >= exclusiveMaximum {schema['exclusiveMaximum']}")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{path}: shorter than minLength {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"{path}: longer than maxLength {schema['maxLength']}")
        if isinstance(schema.get("pattern"), str):
            try:
                if not re.search(schema["pattern"], value):
                    errors.append(f"{path}: does not match pattern {schema['pattern']!r}")
            except re.error:
                pass  # reported separately by the linter
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{path}: fewer than minItems {schema['minItems']}")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{path}: more than maxItems {schema['maxItems']}")
        if isinstance(schema.get("items"), dict):
            for i, item in enumerate(value):
                errors.extend(validate(item, schema["items"], f"{path}[{i}]", root=root, depth=depth))
    if isinstance(value, dict):
        props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        for req in schema.get("required", []) if isinstance(schema.get("required"), list) else []:
            if req not in value:
                errors.append(f"{path}: missing required property {req!r}")
        extra = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in props:
                errors.extend(validate(item, props[key], f"{path}.{key}", root=root, depth=depth))
            elif extra is False:
                errors.append(f"{path}: unexpected property {key!r}")
            elif isinstance(extra, dict):
                errors.extend(validate(item, extra, f"{path}.{key}", root=root, depth=depth))
    for key in ("allOf",):
        for sub in schema.get(key, []) or []:
            errors.extend(validate(value, sub, path, root=root, depth=depth))
    if isinstance(schema.get("anyOf"), list) and schema["anyOf"]:
        if all(validate(value, s, path, root=root, depth=depth) for s in schema["anyOf"]):
            errors.append(f"{path}: does not match any anyOf option")
    if isinstance(schema.get("oneOf"), list) and schema["oneOf"]:
        matches = sum(1 for s in schema["oneOf"] if not validate(value, s, path, root=root, depth=depth))
        if matches != 1:
            errors.append(f"{path}: matches {matches} oneOf options, expected exactly 1")
    return errors
