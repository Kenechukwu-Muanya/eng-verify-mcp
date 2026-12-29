# Benchmark v1 results (v0.1.1 pilot): Gemini Neon High, 30 engineering traps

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

## Fixes queued for v0.1.2

Accept `^` as power or return a retry-friendly diagnostic naming `**`, clearer bounds-unit guidance, clearer rpm/unit conversion handling, and error messages an agent can recover from without giving up.

## Flash-Lite native harness

Harness v1 JSON-string schema: A23 B23 C30.
Harness v2 native schema clean rerun: A18 B27 C29.
B losses: case8 non-JSON final, case10 omitted derating/unitless bounds, case29 wrong bounds/conclusion.
C loss case29 tolerance conclusion.
No accuracy over Python claim. Value is near-Python without arbitrary code execution plus deterministic receipts.
