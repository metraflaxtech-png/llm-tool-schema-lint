from tool_schema_lint.validate import validate

S = {
    "type": "object",
    "properties": {
        "q": {"type": "string", "minLength": 2, "pattern": "^[a-z ]+$"},
        "n": {"type": "integer", "minimum": 1, "maximum": 5},
        "tags": {"type": "array", "items": {"type": "string"}, "maxItems": 2},
        "mode": {"enum": ["a", "b"]},
        "maybe": {"type": ["string", "null"]},
    },
    "required": ["q"],
    "additionalProperties": False,
}


def test_valid():
    assert validate({"q": "hello", "n": 3, "tags": ["x"], "mode": "a", "maybe": None}, S) == []


def test_each_keyword_reports():
    assert validate({}, S) == ["$: missing required property 'q'"]
    assert "expected string" in validate({"q": 1}, S)[0]
    assert any("minLength" in e for e in validate({"q": "a"}, S))
    assert any("pattern" in e for e in validate({"q": "ABC"}, S))
    assert any("maximum" in e for e in validate({"q": "ok", "n": 9}, S))
    assert any("expected integer" in e for e in validate({"q": "ok", "n": True}, S))
    assert any("$.tags[0]" in e for e in validate({"q": "ok", "tags": [1]}, S))
    assert any("maxItems" in e for e in validate({"q": "ok", "tags": ["a", "b", "c"]}, S))
    assert any("not one of" in e for e in validate({"q": "ok", "mode": "z"}, S))
    assert any("unexpected property 'zz'" in e for e in validate({"q": "ok", "zz": 1}, S))


def test_combinators_and_booleans():
    assert validate(1, {"anyOf": [{"type": "string"}, {"type": "integer"}]}) == []
    assert validate(1.5, {"anyOf": [{"type": "string"}, {"type": "integer"}]})
    assert validate(1, {"oneOf": [{"type": "integer"}, {"type": "number"}]})  # matches both
    assert validate("x", {"allOf": [{"type": "string"}, {"minLength": 2}]})
    assert validate(1, True) == [] and validate(1, False) == ["$: no value allowed"]
    assert validate(2.0, {"type": "integer"}) == []
