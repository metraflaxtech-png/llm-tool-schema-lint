import json
import sys
from pathlib import Path

from tool_schema_lint.cli import main

ROOT = Path(__file__).resolve().parent.parent
FAKE = Path(__file__).resolve().parent / "fake_mcp_server.py"


def test_good_example_passes_strict(capsys):
    assert main([str(ROOT / "examples/good-openai-tools.json"), "--strict"]) == 0
    assert "0 error(s), 0 warning(s)" in capsys.readouterr().out


def test_bad_example_fails_with_codes(capsys):
    assert main([str(ROOT / "examples/bad-tools.json")]) == 1
    out = capsys.readouterr().out
    for code in ("TSL001", "TSL003", "TSL006", "TSL009", "TSL020"):
        assert code in out


def test_json_format(capsys):
    main([str(ROOT / "examples/bad-tools.json"), "--format", "json"])
    data = json.loads(capsys.readouterr().out)
    assert data["errors"] > 0 and data["sources"][0]["tools"] == 4


def test_warnings_only_and_strict(tmp_path):
    f = tmp_path / "t.json"
    f.write_text(json.dumps({"name": "lookup_word", "description": "Look a word up.", "inputSchema": {"type": "object"}}))
    assert main([str(f)]) == 0
    assert main([str(f), "--strict"]) == 1
    assert main([str(f), "--strict", "--disable", "tsl004"]) == 0


def test_stdin(monkeypatch, capsys):
    import io
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"name": "x y", "inputSchema": {"type": "object"}})))
    assert main(["-"]) == 1


def test_usage_errors(tmp_path, capsys):
    assert main([]) == 2
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert main([str(bad)]) == 2
    other = tmp_path / "other.json"
    other.write_text('{"hello": 1}')
    assert main([str(other)]) == 2
    assert main([str(tmp_path / "missing.json")]) == 2


def test_lint_a_live_mcp_server(capsys):
    rc = main(["--mcp", f"{sys.executable} {FAKE}"])
    out = capsys.readouterr().out
    assert rc == 1
    assert "do: error TSL003" in out and "read_note" not in out
    assert "2 tool(s) checked" in out


def test_mcp_errors(tmp_path):
    assert main(["--mcp", "definitely-not-a-real-command-xyz"]) == 2
    silent = tmp_path / "silent.py"
    silent.write_text("import time\ntime.sleep(30)\n")
    assert main(["--mcp", f"{sys.executable} {silent}", "--timeout", "1"]) == 2
    dies = tmp_path / "dies.py"
    dies.write_text("import sys\nsys.exit(0)\n")
    assert main(["--mcp", f"{sys.executable} {dies}"]) == 2


def test_github_format_annotates_file_findings(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    file = Path("tools,100%.json")
    file.write_text(json.dumps({
        "name": "lookup_word",
        "description": "Look a word up.",
        "inputSchema": {
            "type": "object",
            "properties": {"q\nnext": {"type": "string"}},
            "required": ["missing%"],
        },
    }), encoding="utf-8")

    assert main([str(file), "--format", "github"]) == 1
    out = capsys.readouterr()
    assert out.err == ""
    assert out.out.splitlines() == [
        "::warning title=TSL004,file=tools%2C100%25.json::lookup_word: description is very short"
        " (15 chars); say what it does and when to use it",
        "::error title=TSL006,file=tools%2C100%25.json::lookup_word:"
        " required property 'missing%25' is not defined in properties",
        "::warning title=TSL007,file=tools%2C100%25.json::lookup_word/properties/q%0Anext:"
        " property has no description; models rely on it to fill the value",
        "1 tool(s) checked: 1 error(s), 2 warning(s)",
    ]


def test_github_format_stdin_omits_file_and_preserves_strict(monkeypatch, capsys):
    import io

    tool = {"name": "lookup_word", "description": "Look a word up.", "inputSchema": {"type": "object"}}
    expected = [
        "::warning title=TSL004::lookup_word: description is very short"
        " (15 chars); say what it does and when to use it",
        "1 tool(s) checked: 0 error(s), 1 warning(s)",
    ]
    for flags, status in (([], 0), (["--strict"], 1)):
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(tool)))
        assert main(["-", "--format", "github", *flags]) == status
        assert capsys.readouterr().out.splitlines() == expected


def test_github_format_mcp_omits_file(capsys):
    assert main(["--mcp", f"{sys.executable} {FAKE}", "--format", "github"]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "::warning title=TSL012::do: name 'do' is too generic; use verb_noun like search_issues",
        "::error title=TSL003::do: tool has no description; the model cannot tell when to call it",
        "::warning title=TSL008::do/properties/x: property has no 'type'; models guess the shape",
        "::warning title=TSL007::do/properties/x: property has no description; models rely on it to fill the value",
        "2 tool(s) checked: 1 error(s), 3 warning(s)",
    ]


def test_ignore_is_repeatable_and_unknown_code_is_an_error(tmp_path, capsys):
    doc = {"name": "run", "description": "Short.", "inputSchema": {"type": "object"}}
    file = tmp_path / "tools.json"
    file.write_text(json.dumps(doc))
    assert main([str(file), "--strict", "--ignore", "tsl004", "--ignore", "TSL012", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["sources"][0]["findings"] == []
    assert main([str(file), "--ignore", "TSL099"]) == 2
    assert "unknown ignore code: TSL099" in capsys.readouterr().err


def test_inline_ignore_is_scoped_and_typo_is_reported(tmp_path, capsys):
    doc = {"name": "lookup_word", "description": "Short.", "inputSchema": {
        "type": "object", "$comment": "tsl-ignore TSL004",
        "properties": {"left": {"type": "string", "$comment": "tsl-ignore TSL007"},
                       "leftover": {"type": "string"}}}}
    file = tmp_path / "tools.json"
    file.write_text(json.dumps(doc))
    assert main([str(file), "--strict", "--format", "json"]) == 1
    findings = json.loads(capsys.readouterr().out)["sources"][0]["findings"]
    assert [(f["code"], f["path"]) for f in findings] == [("TSL007", "/properties/leftover")]
    doc["inputSchema"]["properties"]["left"]["$comment"] = "tsl-ignore TSL0070"
    file.write_text(json.dumps(doc))
    assert main([str(file)]) == 2
    assert "unknown ignore code: TSL0070" in capsys.readouterr().err
