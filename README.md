# llm-tool-schema-lint

**Lint LLM function-calling and tool-use schemas, including MCP server tools, before your model sees them. Catches missing descriptions, broken JSON Schema, OpenAI strict-mode violations, and examples that do not validate. Works with OpenAI, Anthropic, and MCP formats. Python CLI, zero dependencies.**

[![CI](https://github.com/metraflaxtech-png/llm-tool-schema-lint/actions/workflows/ci.yml/badge.svg)](https://github.com/metraflaxtech-png/llm-tool-schema-lint/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![Dependencies: none](https://img.shields.io/badge/dependencies-none-brightgreen)

A model can only call your tools as well as you describe them. A missing parameter description, a `"type": "str"` typo, or a `required` field that does not exist will not crash anything. The model just calls the tool wrong, quietly. This linter finds those problems in CI, in the JSON you send to the API, or straight from a running MCP server.

## Quick start (under a minute)

```bash
pipx install git+https://github.com/metraflaxtech-png/llm-tool-schema-lint.git
# or: uvx --from git+https://github.com/metraflaxtech-png/llm-tool-schema-lint.git llm-tool-schema-lint --help

llm-tool-schema-lint tools.json                      # OpenAI, Anthropic, or MCP tool definitions
llm-tool-schema-lint --mcp "python -m my_mcp_server" # lint a live MCP server's tools/list
```

Exit code is `1` when there are errors (`--strict` also fails on warnings), so it drops straight into CI.

### Suppressing a finding

Repeat `--ignore CODE` to omit known findings from all output and the exit
status, for example `--strict --ignore TSL004 --ignore TSL012`. Unknown
codes are errors. The existing comma-separated `--disable` option still works.

For one tool or property, add a JSON Schema comment in its input schema:
`{"type": "string", "$comment": "tsl-ignore TSL007"}`. Use a space-separated
list for multiple codes. A directive applies to that schema node and its
descendants, not sibling properties or other tools. Put the comment on the
root input schema to cover the tool's own findings. Cross-tool rules (for
example duplicate names) can only be disabled globally.

## Example output

`llm-tool-schema-lint examples/bad-tools.json`:

```text
examples/bad-tools.json: run: warning TSL012 name 'run' is too generic; use verb_noun like search_issues
examples/bad-tools.json: run: warning TSL004 description is very short (7 chars); say what it does and when to use it
examples/bad-tools.json: run: error TSL006 required property 'timeout' is not defined in properties
examples/bad-tools.json: run/properties/cmd: error TSL009 unknown type 'str' (valid: array, boolean, integer, null, number, object, string)
examples/bad-tools.json: run/properties/cmd: warning TSL007 property has no description; models rely on it to fill the value
examples/bad-tools.json: run/properties/args: warning TSL010 array has no 'items' schema
examples/bad-tools.json: run/properties/options: warning TSL013 object with no properties; describe the expected keys or set additionalProperties
examples/bad-tools.json: run/examples/0: error TSL020 example does not match the schema: $: missing required property 'timeout'
examples/bad-tools.json: get user: error TSL001 name must match ^[a-zA-Z0-9_-]{1,64}$ (OpenAI and Anthropic reject other names)
examples/bad-tools.json: get user: error TSL003 tool has no description; the model cannot tell when to call it
examples/bad-tools.json: getUser/properties/id: error TSL016 invalid regex pattern: unterminated character set at position 1
examples/bad-tools.json: get_user: warning TSL015 name is confusingly similar to 'getUser'
4 tool(s) checked: 6 error(s), 6 warning(s)
```

Pointed at a real MCP server ([mcp-server-repo-context](https://github.com/metraflaxtech-png/mcp-server-repo-context) before we fixed it), it flagged seven tool parameters with no description. We added them in one commit.

## Accepted input

Any of these, in one file or several:

| Shape | Example |
| --- | --- |
| OpenAI tools | `{"type": "function", "function": {"name", "description", "parameters", "strict"?}}` |
| OpenAI legacy functions | `{"name", "description", "parameters"}` |
| Anthropic tools | `{"name", "description", "input_schema"}` |
| MCP tools | `{"name", "description", "inputSchema"}` |
| Containers | a list of tools, `{"tools": [...]}`, `{"functions": [...]}`, or a raw MCP `tools/list` JSON-RPC response |

Use `-` to read from stdin, `--format json` for machine-readable output, and `--disable TSL007,TSL012` to switch rules off.

## Rules

| Code | Severity | Checks |
| --- | --- | --- |
| TSL001 | error | Tool name matches `^[a-zA-Z0-9_-]{1,64}$` |
| TSL002 | error | Duplicate tool names (points to each later definition) |
| TSL003 | error | Tool has a description |
| TSL004 | warning | Description is more than a few words |
| TSL005 | error | Parameters schema is `"type": "object"` |
| TSL006 | error | Every `required` name exists in `properties` (warning for duplicates) |
| TSL007 | warning | Every property has a description (anyOf/oneOf branches and array items exempt) |
| TSL008 | warning | Every property has a `type` (or enum/const/anyOf/oneOf/allOf/$ref) |
| TSL009 | error | `type` values are valid JSON Schema types; schemas are objects |
| TSL010 | warning | Arrays declare `items` |
| TSL011 | error / warning | `enum` is a non-empty array / has no duplicates |
| TSL012 | warning | Name is not a generic word like `run`, `do`, `process` |
| TSL013 | warning | Nested objects describe their properties |
| TSL014 | error | OpenAI `strict: true`: every property required and `additionalProperties: false` at every level |
| TSL015 | warning | Names that differ only by case or separator (`get_user` vs `getUser`) |
| TSL016 | error | `pattern` is a valid regex |
| TSL017 | error | Local `$ref` (`#/$defs/...` or `#/definitions/...`) resolves inside the tool schema |
| TSL018 | warning | Tool descriptions stay within 1024 characters and property descriptions within 300 |
| TSL019 | error | Each default validates against its own schema node |
| TSL020 | error | Every entry in the schema's `examples` array validates against the schema |

### Test your examples

Put sample arguments in the standard JSON Schema `examples` keyword and the linter validates each one:

```json
"parameters": {
  "type": "object",
  "properties": { "query": { "type": "string", "description": "Keywords" } },
  "required": ["query"],
  "examples": [{ "query": "login timeout" }]
}
```

## Use it in CI

```yaml
- run: pipx install git+https://github.com/metraflaxtech-png/llm-tool-schema-lint.git
- run: llm-tool-schema-lint --strict --format github tools/*.json
# or, for an MCP server in this repo:
- run: llm-tool-schema-lint --strict --mcp "python -m my_server"
```

`--format github` emits GitHub Actions error and warning annotations, with a
file reference for JSON file inputs. Stdin and MCP server inputs have no file
reference. The usual summary and exit codes are unchanged.

## Python API

```python
import json
from tool_schema_lint import lint_tools, load_tools

findings = lint_tools(load_tools(json.load(open("tools.json"))))
for f in findings:
    print(f.severity, f.code, f.tool, f.path, f.message)
```

## FAQ

**How do I write good tool descriptions for function calling?**
Say what the tool does and when to use it in the tool description, and give every parameter its own description with units, formats, and defaults. TSL003, TSL004, and TSL007 check that these exist.

**Why does OpenAI reject my schema in strict mode?**
With `strict: true`, every property must be listed in `required` (use `"type": ["string", "null"]` for optional values) and every object needs `"additionalProperties": false`. TSL014 points at the exact object.

**How do I check the tools my MCP server exposes?**
`llm-tool-schema-lint --mcp "<command that starts your server>"`. It runs `initialize` and `tools/list` over stdio, then lints the result. It does not call any tools.

**Does it validate full JSON Schema?**
It checks the parts tool schemas use in practice (types, properties, required, items, enum, const, ranges, lengths, patterns, anyOf/oneOf/allOf, additionalProperties). `$ref` resolution is not supported yet.

**Is it safe to run on my server?**
`--mcp` starts the command you give it and sends only `initialize` and `tools/list`. Treat that command like any other you run locally.

## Development

```bash
python3 -m pip install -e ".[dev]"
python3 -m pytest
```

CI runs on Linux (Python 3.10–3.13), macOS, and Windows. See [CONTRIBUTING.md](CONTRIBUTING.md) and the [good first issues](https://github.com/metraflaxtech-png/llm-tool-schema-lint/labels/good%20first%20issue). Questions or ideas? Open a [discussion](https://github.com/metraflaxtech-png/llm-tool-schema-lint/discussions). Please follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Contributors

Thanks to everyone who has contributed:

- [@suirindo](https://github.com/suirindo) — TSL019 lint for default values that do not match their schema, `--format github` for inline GitHub Actions annotations, and TSL018 warnings for long descriptions

## License

[MIT](LICENSE) © 2026 Sangram More

## More from metraflaxtech-png

- [llm-output-extract](https://github.com/metraflaxtech-png/llm-output-extract): extract and validate structured output from LLM replies (Markdown fences, broken JSON, XML/tool-call tags, JSON Schema checks)
- [claude-code-subagents](https://github.com/metraflaxtech-png/claude-code-subagents): ready-to-use Claude Code subagents (code-reviewer, test-writer, doc-updater, debugger, security-auditor) plus a subagent front matter linter
- [claude-code-hooks-starter](https://github.com/metraflaxtech-png/claude-code-hooks-starter): tested Claude Code hooks that block secret-file edits, auto-format after edits, and run tests on Stop
- [mcp-server-test-runner](https://github.com/metraflaxtech-png/mcp-server-test-runner): MCP server that lets AI coding agents run your tests (pytest, go test, cargo, Jest, Vitest) and get structured failures
- [agent-toolbelt](https://github.com/metraflaxtech-png/agent-toolbelt): ready-to-use skills, rules, and prompts for AI coding agents (Claude Code, Cursor, AGENTS.md)
- [prompttest](https://github.com/metraflaxtech-png/prompttest): regression-test LLM prompts with YAML suites in CI
- [mcp-server-repo-context](https://github.com/metraflaxtech-png/mcp-server-repo-context): MCP server giving Claude Code and Cursor token-budgeted repo context
- [agents-md-sync](https://github.com/metraflaxtech-png/agents-md-sync): one source for AGENTS.md, CLAUDE.md, Cursor rules, and Copilot instructions
- [mcp-server-docs-search](https://github.com/metraflaxtech-png/mcp-server-docs-search): MCP server that lets AI agents search your local Markdown docs
- [mcp-server-git-history](https://github.com/metraflaxtech-png/mcp-server-git-history): MCP server giving AI coding agents read-only git history (blame, line history, churn)
