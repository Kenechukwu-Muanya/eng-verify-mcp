# eng-verify-mcp

<!-- mcp-name: io.github.Kenechukwu-Muanya/eng-verify-mcp -->

## Stop AI agents from shipping Mars Climate Orbiter bugs.

`eng-verify-mcp` is an atomic, unit-typed engineering sign-off gate for AI agents. It is not a generic calculator and not a generic unit converter.

An agent states a calculation, its inputs with units, the output unit it expects, and the result it claims. This server recomputes the calculation deterministically, checks dimensions, applies bounds, derating, and safety factors where supplied, and returns a clear PASS, WARN, FAIL, or ERROR status the agent must respect before it reports a number to a human.

If the units do not line up, if a temperature offset is handled wrong, if the claimed answer is off by a factor of 1000, or if a datasheet bound is crossed, the answer is FAIL or ERROR with a machine-readable reason. The agent then has to fix its work instead of shipping a confident, wrong number.

### Install

Install:

```bash
uvx eng-verify-mcp
```

Zero-install path for MCP clients. Published on PyPI as eng-verify-mcp.

From source:

```bash
# Clone this repository, then from the repository root:
pip install .
```

For development:

```bash
pip install -e ".[dev]"
```

Requirements: Python 3.11 or newer.

### MCP client configuration

Generic MCP client example, including Claude Code style `mcpServers` configuration, using the published `uvx` command.

```json
{
  "mcpServers": {
    "eng-verify": {
      "command": "uvx",
      "args": ["eng-verify-mcp"]
    }
  }
}
```

From-source variant of the same example:

```json
{
  "mcpServers": {
    "eng-verify": {
      "command": "eng-verify-mcp",
      "args": []
    }
  }
}
```

Codex and Gemini CLI style example: clients that accept an MCP server command and argument list can point at the same entry point. The exact config file and key names vary by client, so treat this as the shape to adapt to your client documentation:

```json
{
  "mcpServers": {
    "eng-verify": {
      "command": "uvx",
      "args": ["eng-verify-mcp"],
      "env": {}
    }
  }
}
```

No API key is required. Verification runs locally and deterministically.

## The demo: a claim that must not pass

A cantilever bending stress check. The agent claims the stress is `0.1 MPa`. The inputs say otherwise.

|  | Agent claim | Deterministic check |
| --- | --- | --- |
| Expression | `F * L * c / I` | `F * L * c / I` |
| Inputs | `F = 500 N`, `L = 600 mm`, `c = 15 mm`, `I = 45000 mm^4` | Same inputs, parsed with units |
| Claimed result | `0.1 MPa` | Recomputed: `100 MPa` |
| Status | Agent was ready to report `0.1 MPa` | **FAIL: `CLAIM_MISMATCH`** |

The agent calls `verify_calculation`:

```json
{
  "expression": "F * L * c / I",
  "inputs": {
    "F": "500 N",
    "L": "600 mm",
    "c": "15 mm",
    "I": "45000 mm^4"
  },
  "output_unit": "MPa",
  "claimed_result": "0.1 MPa"
}
```

The gate rejects the claim. This is the verbatim output:

```json
{
  "status": "FAIL",
  "computed": {
    "value": 100.0,
    "unit": "MPa",
    "si_value": 100000000.0,
    "si_unit": "kg/m/s²",
    "dimensionality": "[mass] / [length] / [time] ** 2",
    "worst_case_min": 100.0,
    "worst_case_max": 100.0
  },
  "dimensional_check": {
    "consistent": true,
    "dimensionality": "[mass] / [length] / [time] ** 2"
  },
  "bounds_check": null,
  "claim_check": {
    "claimed": "0.1 MPa",
    "matches": false,
    "claimed_value": 0.1,
    "claimed_unit": "MPa",
    "abs_error": 99.9,
    "rel_error": 0.9990000000000001,
    "rel_tol": 0.0001,
    "abs_tol": 0.0
  },
  "diagnostics": [
    {
      "severity": "FAIL",
      "code": "CLAIM_MISMATCH",
      "message": "Claimed 0.1 MPa but computed 100 MPa (relative error 0.999).",
      "hint": "Recompute with the verified value; check unit prefixes (mm vs m, MPa vs Pa) and dropped factors."
    }
  ]
}
```

Run the same check offline, with no API key:

```bash
python examples/offline_llm_bug_demo.py
```

That is the whole point. The agent does not get to argue with the arithmetic. It self-corrects: it rechecks its unit handling, finds the factor-of-1000 slip between pascals and megapascals in its own reasoning, and only then reports the verified value, `100 MPa`, or reruns the check with the corrected claim:

```json
{
  "expression": "F * L * c / I",
  "inputs": {
    "F": "500 N",
    "L": "600 mm",
    "c": "15 mm",
    "I": "45000 mm^4"
  },
  "output_unit": "MPa",
  "claimed_result": "100 MPa"
}
```

With a datasheet or design bound attached, the same call also checks the result against that bound:

```json
{
  "expression": "F * L * c / I",
  "inputs": {
    "F": "500 N",
    "L": "600 mm",
    "c": "15 mm",
    "I": "45000 mm^4"
  },
  "output_unit": "MPa",
  "claimed_result": "100 MPa",
  "bounds": {
    "max": "250 MPa"
  }
}
```

## Benchmark: 30 engineering traps across two model tiers

30 frozen engineering traps (units, bounds, derating, tolerance), one run each
condition, k=1. Full protocol, losses and limitations:
[benchmark/RESULTS.md](benchmark/RESULTS.md).

| Run | Alone | + eng-verify-mcp | + Python |
|---|---:|---:|---:|
| `gemini-3.5-flash-lite`, verifier v0.1.2, native function declarations (not MCP transport), k=1 | 18/30 | **27/30** | 29/30 |
| Gemini flagship Neon High, verifier v0.1.1, mediated browser relay, k=1 | 30/30 | 26/30 | 30/30 |

Read that honestly. On the flagship there was no accuracy lift to claim: it was
already at ceiling, and the verifier condition lost 4 cases to tool friction,
not wrong engineering. On Flash-Lite the observed lift on this frozen set was
18 to 27 (exact McNemar p=0.0039), with Python at 29; the verifier regressed
on zero cases bare Flash-Lite got right, and verifier vs Python was not
statistically significant at n=30 (exact McNemar p=0.50). That is an observed
pilot result, not a guaranteed lift: bare Flash-Lite moved from 23/30 in
harness v1 to 18/30 in the clean v2 rerun even though the bare condition's
request was unchanged by the v2 tool-schema fix, so k=1 sampling variance is
visible in the data. The verifier path needs no
arbitrary code execution, and every check leaves a deterministic
PASS/WARN/FAIL receipt instead of prose you have to trust. That receipt is the
product. One model family, losses and paired statistics disclosed in the
results file.

## Tools

Three tools only in v0.1. Each one is atomic: one check, one status, no hidden state.

| Tool | Inputs | Outputs |
| --- | --- | --- |
| `verify_calculation` | `expression` (string, required); `inputs` (map of name to quantity string such as `"10 kohm +- 5%"`, bare number for dimensionless, or object `{value, unit, tol_pct, tol_abs}`); `output_unit` (optional string); `claimed_result` (optional quantity string, or bare number only when `output_unit` is set); `rel_tol` / `abs_tol` (optional claim tolerances); `bounds` (optional object: `min`, `max`, `typical`, `abs_min`, `abs_max` quantity strings, `derating_factor`, `safety_factor` `{limit, min_required, warn_below, mode}`) | `status` PASS/WARN/FAIL/ERROR; `computed` value, unit, SI value, tolerance worst case; `dimensional_check`; `bounds_check` with margins, utilisation, actual and worst-case safety factor; `claim_check`; `diagnostics` with severity, code, message, hint |
| `check_equation` | `equation` (`"LHS = RHS"`, required); `variables` (map of name to quantity string or object; note the name differs from `verify_calculation`'s `inputs`); `solve_for` (optional variable name, may be omitted from `variables`); `reference_expression` (optional independent formula, cross-checked against the numeric solutions (passes if any root matches)); `output_unit` (optional); `rel_tol` (optional) | `status` PASS/WARN/FAIL/ERROR; `dimensionally_consistent`; LHS/RHS dimensionality; `symbolic_solutions`; `numeric_solutions` with value, unit, SI value; `diagnostics` |
| `convert_quantity` | `value` (number, required), `from_unit` (string, required), `to_unit` (string, required) | `status` PASS or ERROR; converted `value` and `unit`; `from_value` / `from_unit` echoed; `factor_or_offset_note`; `diagnostics` |

Notes on the shapes:

- Quantity strings carry their units, for example `"500 N"`, `"600 mm"`, `"45 degC"`, `"10 kohm +- 5%"`, `"2.5 K/W"`. Bare numbers in `inputs`/`variables` are dimensionless. A bare numeric `claimed_result` is rejected unless `output_unit` is set, in which case it is read in that unit; a quantity string such as `"100 MPa"` is always unambiguous.
- Parameter naming: `verify_calculation` takes `inputs`, `check_equation` takes `variables`. Same map shape, different name, kept for compatibility and stated in both tool descriptions.
- Statuses: PASS (all checks clear), WARN (derating exceeded, tolerance corner breaching an operating bound, safety factor below `warn_below`, ambiguous bare angle), FAIL (claim mismatch, operating bound breached at nominal, absolute bound breached at nominal or corner, safety factor below `min_required` at nominal or tolerance worst case), ERROR (dimensional mismatch, offset-unit misuse, unparseable or unsafe input).
- `verify_calculation` is the sign-off gate. Use it whenever an agent is about to state an engineering result.
- `check_equation` solves for one unknown while checking that both sides of the equation agree dimensionally.
- `convert_quantity` exists for the narrow job of a single conversion. It is deliberately not the headline feature.

## CLI

The same checks are available from the command line as `eng-verify`, for scripts, CI jobs, and humans who want to reproduce an agent claim.

Check a calculation:

```bash
eng-verify check \
  --expression "F * L * c / I" \
  --input F="500 N" \
  --input L="600 mm" \
  --input c="15 mm" \
  --input I="45000 mm^4" \
  --output-unit MPa \
  --claimed "0.1 MPa"
```

Expected outcome for that command: status FAIL with code `CLAIM_MISMATCH`, because the computed result is `100 MPa`, not `0.1 MPa`. The `--input` flag is repeatable, one `NAME="quantity"` pair per input. CLI exit codes: 0 for PASS/WARN, 1 for FAIL, 2 for ERROR or usage problems, including malformed `--json` payloads, which return a structured JSON error instead of a traceback.

Solve an equation for one variable:

```bash
eng-verify solve \
  --equation "V = I * R" \
  --var V="12 V" \
  --var R="4 ohm" \
  --solve-for I \
  --output-unit A
```

The `--var` flag is repeatable, one `NAME="quantity"` pair per known variable.

Convert a single quantity:

```bash
eng-verify convert 100 degC K
```

JSON mode, for piping a payload from a file or another program. The `-` argument reads the JSON payload from standard input:

```bash
eng-verify check --json - < payload.json
```

Example `payload.json`:

```json
{
  "expression": "F * L * c / I",
  "inputs": {
    "F": "500 N",
    "L": "600 mm",
    "c": "15 mm",
    "I": "45000 mm^4"
  },
  "output_unit": "MPa",
  "claimed_result": "0.1 MPa"
}
```

## Safety model

Agents produce expressions. Expressions are untrusted input. The verifier treats them that way.

- **AST whitelist parsing:** expressions are parsed into an abstract syntax tree and only whitelisted node types, operators, and functions are allowed. Anything outside the whitelist is rejected, not executed.
- **No `eval`, no `exec`, no `sympify`:** user supplied text is never handed to Python evaluation or to a permissive symbolic parser. Symbolic work happens only on trees the verifier built itself from whitelisted nodes.
- **Unit-typed inputs:** every input is a quantity with a unit, checked with Pint dimensional analysis. Adding metres to seconds fails. Claiming pascals where the expression produces newtons fails.
- **Offset temperature guards:** offset units such as `degC` and `degF` get special handling. Absolute temperatures, temperature differences, and compound expressions are distinguished, and ambiguous or physically wrong offset arithmetic is rejected instead of quietly producing a plausible number. Offset plus offset and offset plus kelvin are rejected; kelvin plus kelvin is allowed, because kelvin is a ratio scale and film-temperature style averages need it.
- **Tolerance corners:** where inputs carry tolerances, the check evaluates worst-case corners, not just the nominal value, so a design that only passes at nominal does not get a clean pass.
- **Bounds, derating, and safety factors:** results can be checked against user-supplied datasheet bounds. Exceeding a derated limit while staying inside the raw bound is a WARN (`DERATING_EXCEEDED`), not a FAIL. A safety factor below `min_required` is a FAIL, checked at nominal and at the tolerance worst case. Derating and safety factors are rejected on offset temperature units (degC/degF), where a ratio depends on the arbitrary zero of the scale; derate the temperature rise in delta_degC or kelvin instead.
- **Symbolic timeout:** exponent and polynomial-degree caps reject runaway powers such as `9**9**9` before solving. Solving itself is time-bounded: SIGALRM on Unix main threads, and a spawned worker process that is terminated at the deadline elsewhere (Windows, worker threads).
- **Deterministic statuses:** the same inputs produce the same status. There is no model call inside the gate and no randomness to hide behind.

## Why this is different

A converter answers "what is 100 degC in kelvin?" That is useful and it is not enough. Agents rarely fail on a single isolated conversion. They fail on coupled calculations where units interact across terms, where a tolerance stack-up crosses a limit, or where a datasheet maximum is treated as a target.

- **Coupled expressions:** expressions such as an ambient temperature plus a thermal rise, `T_amb + P * theta`, with `T_amb` in `degC`, `P` in `W`, and `theta` in `K/W`, are evaluated as one unit-typed whole. Offset and difference temperatures are kept straight across the whole expression, not converted piecemeal by the agent.
- **Tolerance corners:** nominal, minimum, and maximum corners are checked so worst-case combinations cannot sneak past a bound.
- **Datasheet bounds:** minimum and maximum limits from a datasheet are first-class inputs to the check, not a comment in the agent transcript.
- **Derating:** operating limits can be tightened by an explicit derating factor for voltage, power, stress, or temperature rise. Exceeding the derated limit while staying inside the rating is a WARN, so reliability policy violations are visible without being confused with hard limit breaches.
- **Safety factors:** the actual factor is `limit / result` in `upper_limit` mode, or `result / limit` in `lower_limit` mode, compared against `min_required` at nominal and at the tolerance worst case. A corner below the required minimum is a FAIL, so "it passes" means it passes with margin across the tolerance stack.
- **Claim checking:** the agent must state its claimed result up front. A mismatch between the claim and the recomputed value is a FAIL, even if the recomputed value would have been within bounds. That catches factor-of-1000 slips, swapped variables, and stale numbers copied from earlier in a conversation.

## Roadmap and cuts

v0.1 is deliberately small:

- Three tools only: `verify_calculation`, `check_equation`, and `convert_quantity`.
- Gauge pressure units `psig` and `barg` are rejected in v0.1. Absolute versus gauge pressure is exactly the kind of ambiguity this tool exists to catch, so it will only be added with explicit reference-pressure handling, not as a silent alias.
- No plotting, no report generation, no material database, no network access.

Future ideas, not promised and not in v0.1:

- Explicit gauge and absolute pressure handling with a required reference pressure.
- Richer tolerance models, including correlated tolerances and statistical stack-ups.
- Named datasheet profiles so bounds, derating curves, and safety factors can be reused across checks.
- Additional domains, such as fluids and rotational mechanics, once the core gate is proven.

## Development

```bash
pip install -e ".[dev]"
ruff check .
pytest
```

## License

MIT. See [LICENSE](LICENSE).
