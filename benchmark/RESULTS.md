# Benchmark v1 results: 30 engineering traps, two harnesses

The two runs below are not identical setups and are not pooled. The flagship
pilot used verifier **v0.1.1** through a mediated browser relay. The
Flash-Lite rerun used verifier **v0.1.2** through native function declarations
against the local Python source, not MCP transport. Both are k=1 pilots on
the same frozen 30 cases.

## Flagship pilot: Gemini Neon High, verifier v0.1.1, mediated browser relay, k=1

Pre-registered pilot, 2026-12-28. Cases frozen and tagged `benchmark-v1-frozen` before model runs. Protocol v8 committed before scored runs. One model, k=1, 30 cases x 3 conditions = 90 runs, randomised order seed 20261228, fresh Temporary Chat each run, Memory/instructions off, clean test account separate from reviewer account.

Conditions: A agent alone, B agent + eng-verify-mcp via operator-simulated mediated relay (Gemini web has no native MCP here), C agent + Python via operator relay. Final numeric accuracy scored at 1% with exact unit, slot-flexible for multi-quantity cases, conclusion map pre-registered.

| Condition | Final correct | Wilson 95% |
|---|---:|---:|
| A alone | 30/30 | 0.886 to 1.000 |
| B + verifier | 26/30 | 0.703 to 0.947 |
| C + Python | 30/30 | 0.886 to 1.000 |

McNemar exact paired A vs B: discordant 4-0, p=0.125. B vs C same. No accuracy lift is claimed. At this ceiling, the result does not show a flagship model needs a verifier to get these answers right.

## What happened underneath

- B losses were tool friction, not wrong engineering: cases 4, 18, 5 used `^` for power and got `FORBIDDEN_SYNTAX`, then refused/errored instead of retrying with `**`. Case 27 hit `BOUNDS_UNIT_MISMATCH`, then Gemini returned a generic error final.
- B noncompliance, answering without a tool call: 3/30, cases 2, 22, 25. Under the pre-registered abort cap. C no-code: 0/30. A hidden-tool evidence: none observed, which is not proof none occurred.
- Pre-tool and expression-translation slips occurred in B/C, including case 19 100 W vs 1000 W and cases 15B/13B double /1000. Condition A passed those cases cleanly without tools, so these are not claimed as verifier wins. Case 28C 0.01 mm was the correct worst-case clearance placed as primary value, a slot choice, not a math slip.
- Verifier value shown here is auditability: a deterministic PASS/WARN/FAIL receipt with computed value, dimensions, bounds, margins and claim check, instead of trusting model prose. That matters for sign-off even when the model is usually right.

## Limitations and deviations, disclosed

Single model family, k=1 pilot, mediated relay not native MCP, same model family helped refine traps on a separate reviewer account, clean account used for runs. Batch 1 relay outputs were sometimes shortened JSON before the exact relay helper was added; one operator relay in case 19B used claimed 1000 W instead of the model claim 100 W and returned matches true, logged. Superscript rendering and textbox newline collapse occurred in batch 1. Case 18B ran out of scheduled order in batch 2. Full batch summaries are in `benchmark/results/neon-pilot/`.

## Fixes shipped in v0.1.2

The flagship losses above were on v0.1.1 and are reported as run, not
overwritten. v0.1.2 then accepted `^` as exponentiation, listed valid bounds
keys in validation errors, and reported dimensional inconsistency when a
solved unit mismatched `output_unit`. A bounds-unit hint showing an explicit
example such as `"1.0 W"` remains a possible later polish; see Flash-Lite
case 10 below.

## Flash-Lite: verifier v0.1.2, native function declarations, k=1

Native harness, not MCP transport: Gemini function declarations called the
local Python source directly. Model: `gemini-3.5-flash-lite`, free API tier.
Harness v1 completed 2026-12-28 UTC; harness v2 completed 2026-12-29. The
harness set no temperature, thinking level, or other `generationConfig`, so
API defaults applied and their exact values were not recorded; that is a
reproducibility limitation. Raw logs:
`benchmark/results/flash-lite-pilot.jsonl` (v1) and
`benchmark/results/flash-lite-pilot-v2.jsonl` (v2), with summaries beside
them.

Harness v1 had a JSON-string schema bug and scored A23 B23 C30. Harness v2
fixed the tool schema and forced final-answer turn, then reran all 90 runs
cleanly with no splicing. The v2 changes touched only the tool conditions:
native `parametersJsonSchema` objects and `VALIDATED` mode for B/C, plus a
forced `NONE` final turn after five tool calls. Condition A received the same
preamble and case prompt with no tools and no tool config in both versions,
so its drop from 23/30 to 18/30 is sampling variance under API defaults, not
a harness change to A; it includes one non-JSON A final in v2 (case 27) and
conclusion flips such as case 8. That variance is why the lift below is
reported as observed on this frozen set, not as a stable effect size.

| Condition | Final correct | Wilson 95% |
|---|---:|---:|
| A alone | 18/30 | 0.423 to 0.754 |
| B + verifier | 27/30 | 0.744 to 0.965 |
| C + Python | 29/30 | 0.833 to 0.994 |

Exact two-sided McNemar on discordant case pairs: A vs B 9-0 in B's favour,
p=0.0039; A vs C 11-0 in C's favour, p=0.00098; B vs C 2-0 in C's favour,
p=0.50. B regressed on zero cases bare Flash-Lite got right; all three B
misses were also A misses. Tool use in v2: B had 1/30 runs with no recorded
tool call and no parseable final (case 8; the exception path does not preserve
any earlier calls) and 3/30 forced-final turns after five tool calls; C
no-code was 0/30.

Read the lift as observed on this frozen set, not a stable guarantee. No
accuracy-over-Python claim is made: B vs C was not
statistically significant at n=30. The value shown is near-Python accuracy in
this pilot without arbitrary code execution, plus deterministic receipts.

### Flash-Lite losses, categorised

- B case 8 (shaft stress/safety factor): no parseable final; the harness
  recorded a JSON parse error. Output-format/harness failure, not a verifier
  calculation failure.
- B case 10 (resistor derating): the verifier accepted `V^2 / R` and computed
  0.64 W, proving the v0.1.2 `^` fix in a live run, but the model supplied
  unitless bounds and omitted `derating_factor`, got `BOUNDS_UNIT_MISMATCH`
  twice, then concluded "Acceptable" despite the 0.5 W derated limit. Model
  tool-argument and conclusion failure, with some tool-UX blame: the hint did
  not explicitly show a bound written with units.
- B case 29 (tolerance stack): the model encoded dimensionless constants with
  bounds 30.1 to 30.3 instead of nominal 30.0 mm against an operating maximum
  of 30.25 mm, so the verifier passed the wrong setup it was given; the final
  conclusion still said "Pass" although its own reasoning recognised
  30.3 > 30.25. Model modelling/conclusion failure.
- C case 29: Python computed nominal 30.0 and worst-case 30.3 correctly, but
  the model wrote the pass test backwards
  (`passes = op_max <= max_tol_total`) and copied the resulting `True`.
  Arithmetic right, logic wrong.

Case 29 is the honest boundary: deterministic tools, verifier or Python,
faithfully execute the setup they are given. They do not rescue a semantic
modelling error made before the math runs.
