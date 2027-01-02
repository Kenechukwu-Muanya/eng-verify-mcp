# Changelog

## [0.1.3] - 2027-01-02

- Add Official MCP Registry ownership marker and server.json metadata.

## [0.1.2] - 2026-12-28

- Accept `^` as exponentiation in expressions instead of rejecting it as bitwise XOR, fixing benchmark v1 tool friction.
- Validation errors list valid bounds keys.
- check_equation reports dimensional inconsistency when solved unit mismatches output_unit.
- Publish benchmark v1 results and chart.

## [0.1.1] - 2026-12-28

### Fixed

- Compare dimensionality as objects instead of strings, so correct mixed-unit
  claims no longer fail with `CLAIM_UNIT_MISMATCH` when dimension ordering
  differs (hydraulic and wire-drop cases).

### Changed

- Guard the PyPI publish workflow so it only runs for release tags starting
  with `v`; non-package tags such as `benchmark-v1-frozen` no longer trigger
  a publish.

## [0.1.0] - 2026-12-28

- Initial public release: deterministic engineering and physics verification
  CLI and MCP server using Pint, SymPy, and Pydantic.
