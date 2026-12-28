# Security

eng-verify-mcp runs locally over stdio and makes no network calls. The expression parser is an allowlist: arbitrary Python, attribute access, and imports are rejected.

If you find a parser escape, a way to execute code through a tool argument, or a verdict that can be silently manipulated, please report it privately through GitHub Security Advisories on this repository instead of opening a public issue. Include the exact tool call that triggers it.

Supported version: the latest release on PyPI.
