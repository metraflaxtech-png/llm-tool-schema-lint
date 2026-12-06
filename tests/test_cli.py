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
