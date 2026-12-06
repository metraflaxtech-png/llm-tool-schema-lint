# Contributing to llm-tool-schema-lint

Thanks for helping. New rules, more input formats, and better messages are all welcome. The [good first issues](https://github.com/metraflaxtech-png/llm-tool-schema-lint/labels/good%20first%20issue) are a concrete starting point.

## Quick start

```bash
git clone https://github.com/metraflaxtech-png/llm-tool-schema-lint.git
cd llm-tool-schema-lint
python3 -m pip install -e ".[dev]"
python3 -m pytest
llm-tool-schema-lint examples/bad-tools.json
```

Python 3.10+ is required. There are **no runtime dependencies**; please keep it that way.

## Project layout

```
src/tool_schema_lint/lint.py        # loading OpenAI / Anthropic / MCP shapes, and every TSL rule
src/tool_schema_lint/validate.py    # small JSON Schema validator used for `examples`
src/tool_schema_lint/mcp_client.py  # start an MCP stdio server and call tools/list
src/tool_schema_lint/cli.py         # argument parsing and output only
examples/                           # one clean and one deliberately broken file; CI lints both
tests/
```

## Adding a rule

1. Pick the next free code (`TSL0xx`) and add the check in `lint.py` (`lint_tool` for per-tool, `_walk` for per-schema-node, `lint_tools` for cross-tool).
2. Decide the severity: **error** only when a provider would reject the schema or a call cannot work; otherwise **warning**.
3. Add a test that triggers it and one that must not (false positives are the main way linters lose trust).
4. Add a row to the rules table in `README.md`.

Please follow the [Code of Conduct](CODE_OF_CONDUCT.md).
