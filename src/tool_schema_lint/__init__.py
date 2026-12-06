"""llm-tool-schema-lint: lint LLM function-calling and MCP tool schemas."""

__version__ = "0.1.0"

from .lint import Finding, Tool, lint_tools, load_tools  # noqa: E402,F401
