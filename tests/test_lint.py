import pytest

from tool_schema_lint.lint import LoadError, Tool, lint_tools, load_tools


def codes(findings):
    return {f.code for f in findings}


def mcp(name="search_docs", desc="Search the project docs by keyword and return matching sections.", schema=None):
    return {"name": name, "description": desc, "inputSchema": schema or {"type": "object", "properties": {"q": {"type": "string", "description": "Query"}}, "required": ["q"]}}


def test_load_all_formats():
    openai = {"type": "function", "function": {"name": "a", "description": "d", "parameters": {"type": "object"}}}
    anthropic = {"name": "b", "description": "d", "input_schema": {"type": "object"}}
    legacy = {"name": "c", "description": "d", "parameters": {"type": "object"}}
    tools = load_tools([openai, anthropic, mcp("d"), legacy])
    assert [t.fmt for t in tools] == ["openai", "anthropic", "mcp", "openai-legacy"]
    assert [t.location for t in load_tools({"tools": [anthropic]})] == ["/tools/0"]
    assert load_tools({"jsonrpc": "2.0", "id": 2, "result": {"tools": [mcp()]}})[0].name == "search_docs"
    assert load_tools({"functions": [legacy]})[0].name == "c"
    assert load_tools(mcp())[0].fmt == "mcp"


def test_load_rejects_unknown_shapes():
    for bad in (42, {"foo": 1}, [{"foo": 1}], {"tools": [{"x": 1}]}):
        with pytest.raises(LoadError):
            load_tools(bad)


def test_clean_tool_has_no_findings():
    assert lint_tools(load_tools(mcp())) == []


def test_name_and_description_rules():
    assert "TSL001" in codes(lint_tools(load_tools(mcp(name="has space"))))
    assert "TSL001" in codes(lint_tools(load_tools(mcp(name="x" * 65))))
    assert "TSL012" in codes(lint_tools(load_tools(mcp(name="process"))))
    assert "TSL003" in codes(lint_tools(load_tools(mcp(desc=""))))
    assert "TSL003" in codes(lint_tools(load_tools(mcp(desc=None))))
    assert "TSL004" in codes(lint_tools(load_tools(mcp(desc="Searches."))))


def test_schema_rules():
    s = {"type": "object", "properties": {
        "a": {"type": "strng", "description": "x"},
        "b": {"description": "no type"},
        "c": {"type": "array", "description": "no items"},
        "d": {"type": "object", "description": "empty obj"},
        "e": {"type": "string", "description": "e", "enum": []},
        "f": {"type": "string", "description": "f", "enum": ["x", "x"]},
        "g": {"type": "string"},
        "h": {"type": "string", "description": "h", "pattern": "(("},
        "i": {"anyOf": [{"type": "string"}, {"type": "null"}], "description": "branches need no description"},
    }, "required": ["a", "zzz"]}
    found = lint_tools(load_tools(mcp(schema=s)))
    assert {"TSL009", "TSL008", "TSL010", "TSL013", "TSL011", "TSL007", "TSL006", "TSL016"} <= codes(found)
    assert not [f for f in found if "/properties/i" in f.path]
    assert "TSL005" in codes(lint_tools(load_tools(mcp(schema={"type": "array"}))))


def test_items_do_not_need_descriptions():
    s = {"type": "object", "properties": {"tags": {"type": "array", "description": "Tags", "items": {"type": "string"}}}}
    assert lint_tools(load_tools(mcp(schema=s))) == []


def test_strict_mode():
    fn = {"type": "function", "function": {"name": "get_weather", "description": "Get the current weather for a city.", "strict": True,
          "parameters": {"type": "object", "properties": {"city": {"type": "string", "description": "City"}, "unit": {"type": "string", "description": "Unit"}}, "required": ["city"]}}}
    msgs = [f.message for f in lint_tools(load_tools(fn)) if f.code == "TSL014"]
    assert any("missing: unit" in m for m in msgs) and any("additionalProperties" in m for m in msgs)


@pytest.mark.parametrize(
    ("property_schema", "expected_problem"),
    [
        ({"type": "integer", "default": 10}, None),
        ({"type": "integer", "default": 0}, None),
        ({"type": ["integer", "null"], "default": None}, None),
        ({"type": "integer", "default": "10"}, "expected integer"),
        ({"type": "string", "enum": ["brief", "full"], "default": "other"}, "not one of"),
        ({"type": "integer", "minimum": 1, "default": 0}, "minimum"),
    ],
)
def test_property_default_validates_against_own_schema(property_schema, expected_problem):
    schema = {"type": "object", "properties": {"limit": {"description": "Limit", **property_schema}}}
    findings = lint_tools(load_tools(mcp(schema=schema)))

    if expected_problem is None:
        assert findings == []
    else:
        finding, = findings
        assert (finding.code, finding.severity, finding.path) == (
            "TSL019", "error", "/properties/limit/default",
        )
        assert expected_problem in finding.message


def test_examples_are_validated():
    s = {"type": "object", "properties": {"n": {"type": "integer", "description": "N", "maximum": 3}}, "required": ["n"], "examples": [{"n": 2}, {"n": 9}, {}]}
    bad = [f for f in lint_tools(load_tools(mcp(schema=s))) if f.code == "TSL020"]
    assert [f.path for f in bad] == ["/examples/1", "/examples/2"]
    s["examples"] = "nope"
    assert "TSL020" in codes(lint_tools(load_tools(mcp(schema=s))))


def test_cross_tool_rules_and_disable():
    tools = load_tools([mcp("get_user"), mcp("getUser"), mcp("get_user")])
    found = lint_tools(tools)
    assert {"TSL002", "TSL015"} <= codes(found)
    assert "TSL015" not in codes(lint_tools(tools, disable={"TSL015"}))


@pytest.mark.parametrize(
    ("names", "later"),
    [
        (["search_docs", "read_note"], []),
        (["search_docs", "Search_docs"], []),
        (["search_docs", "search_docs"], ["/tools/1"]),
        (["search_docs", "read_note", "search_docs", "search_docs"], ["/tools/2", "/tools/3"]),
    ],
)
def test_duplicate_findings_point_to_later_tool_definitions(names, later):
    tools = load_tools({"tools": [mcp(name) for name in names]})
    duplicates = [finding for finding in lint_tools(tools) if finding.code == "TSL002"]
    assert [finding.path for finding in duplicates] == later
    assert all(finding.severity == "error" and "/tools/0" in finding.message for finding in duplicates)
    assert "TSL002" not in codes(lint_tools(tools, disable={"TSL002"}))


def test_non_dict_property_schema():
    s = {"type": "object", "properties": {"a": "string"}}
    assert "TSL009" in codes(lint_tools([Tool("ok_name", "A long enough description here.", s, "mcp", "")]))


def test_local_refs_are_resolved_and_linted():
    schema = {
        "type": "object",
        "properties": {
            "filter": {"$ref": "#/$defs/Filter", "description": "Filter"},
        },
        "$defs": {
            "Filter": {
                "type": "object",
                "description": "A search filter",
                "properties": {
                    "q": {"type": "string", "description": "Query text"},
                },
                "required": ["q"],
                "examples": [{"q": "hello"}],
            }
        },
    }
    assert lint_tools(load_tools(mcp(schema=schema))) == []


def test_missing_ref_is_tsl017():
    schema = {
        "type": "object",
        "properties": {
            "filter": {"$ref": "#/$defs/Missing", "description": "Filter"},
        },
        "$defs": {},
    }
    found = lint_tools(load_tools(mcp(schema=schema)))
    assert "TSL017" in codes(found)
    assert any("Missing" in f.message for f in found if f.code == "TSL017")


def test_recursive_ref_does_not_hang():
    schema = {
        "type": "object",
        "properties": {
            "node": {"$ref": "#/$defs/Node", "description": "Tree node"},
        },
        "$defs": {
            "Node": {
                "type": "object",
                "description": "A tree node",
                "properties": {
                    "name": {"type": "string", "description": "Name"},
                    "child": {"$ref": "#/$defs/Node", "description": "Optional child"},
                },
            }
        },
    }
    findings = lint_tools(load_tools(mcp(schema=schema)))
    assert "TSL017" not in codes(findings)


@pytest.mark.parametrize(("length", "warn"), [(1023, False), (1024, False), (1025, True)])
def test_tool_description_length(length, warn):
    findings = lint_tools(load_tools(mcp(desc="界" * length)))
    assert [(f.code, f.severity, f.path) for f in findings] == (
        [("TSL018", "warning", "")] if warn else []
    )


@pytest.mark.parametrize(("length", "warn"), [(299, False), (300, False), (301, True)])
def test_property_description_length(length, warn):
    schema = {"type": "object", "properties": {"group": {
        "type": "object", "description": "A group of options",
        "properties": {"value": {"type": "string", "description": "界" * length}},
    }}}
    findings = lint_tools(load_tools(mcp(schema=schema)))
    assert [(f.code, f.severity, f.path) for f in findings] == (
        [("TSL018", "warning", "/properties/group/properties/value")] if warn else []
    )


def test_length_warning_only_applies_to_tools_and_named_properties():
    long_text = "a" * 1025
    schema = {"type": "object", "description": long_text, "properties": {"items": {
        "type": "array", "description": "A list of strings",
        "items": {"type": "string", "description": long_text},
    }}}
    assert lint_tools(load_tools(mcp(schema=schema))) == []
    assert lint_tools(load_tools(mcp(desc=long_text)), {"TSL018"}) == []
