# Benchmark runner protocol v4: Gemini Neon flagship (Neon v3 three blockers fixed)

Status: v4, Neon v3 three blockers fixed (slot-flexible scoring, case 27 both safety factors required, Condition A hidden-tool stop rule, relay scratchpad removed). Instruction text unchanged from v3, hashes below still valid. Operator approval BEFORE any model run. Frozen cases unchanged:
`benchmark/cases.json` at tag `benchmark-v1-frozen`, commit
7961ed7fac63dc805cc23956e19a84973ec5cfd3. This document changes execution
protocol only, and must itself be committed before the first run to keep
pre-registration honest.

## Two blockers the original plan did not price in

1. **Contamination.** Neon was the adversarial reviewer: in the existing chat
   in the reviewer account it saw all 30 cases, traps, and correct answers
   across four rounds. Running the benchmark in that account/chat is not a
   blind test, however fresh the chat, because account memory/personalisation
   may carry context and the operator cannot prove it does not.
   Fix: run on a different Google AI Pro account that has never seen the
   benchmark , in Temporary/Incognito chat if available,
   memory/personalisation off where the UI allows, and record those settings.
   Disclose in results: "Reviewer model family = test model family; test run
   on a clean account with no benchmark history." If no clean account exists,
   Neon cannot be flagship; pick another flagship and keep Neon as reviewer.

2. **Neon web chat has no tools.** Gemini in the browser cannot call
   eng-verify-mcp or run our Python sandbox. Conditions B and C must be
   *mediated*: model emits a tool call / Python code, a deterministic local
   runner executes it exactly as emitted, output is pasted back verbatim,
   model gives final answer. This is a faithful simulation of tool use, but
   it is not native MCP. Results must say "mediated tool relay", never
   "agent with MCP" for these runs. A later native run (Claude Code/Codex
   with real MCP) is the v1.1 confirmation.

## Feasibility maths

Original: 30 cases x 3 conditions x k=3 = 270 runs. B/C runs are multi-turn
(tool call, relay, final), so roughly 450-600 browser messages, each a fresh
chat, manually relayed. That is days of browser work and quota risk, and
error-prone transcription would itself threaten validity.

Batching several cases per chat is rejected: cases leak into each other,
model learns the trap pattern within the chat, independence is lost. It saves
chat creation, not turns.

### Recommended amendment (honest, feasible)

- Flagship Neon: **k=1 uniform** across all 30 cases x A/B/C = 90 runs.
  Labelled everywhere "k=1 pilot, single run per case". Report pass@1 only;
  no consistency claim. Add Wilson 95% intervals so nobody over-reads n=30.
- Keep the door open: if pilot shows signal, k=3 confirmation runs later via
  an automated harness (API or coding agent), reported separately, never
  pooled with pilot.
- Secondary models remain k=1 as planned.
- Rationale stated in README: browser-mediated flagship, quota and relay
  cost; amendment committed before first run, cases untouched, no case
  dropped, no failure-only reruns. Uniform k=1 has no selection bias; it
  only widens uncertainty, which the intervals show.

Alternatives rejected: 15-case subset at k=3 (135 runs, breaks frozen
denominator, subset choice invites cherry-picking accusations even if
pre-registered); k=3 A-only plus k=1 B/C (asymmetric, B-vs-C headline still
k=1, complexity for little gain).

90 runs is still substantial: estimate 180-270 messages. Run in batches of
10 cases (30 runs, one condition set per case interleaved), same model
settings, ideally within a few days to limit model drift. Record date/time
per run; if Gemini model label changes mid-pilot, stop and report split.

## Run setup (identical every run)

- Fresh Temporary chat per run. Neon selected, thinking level High.
  No browsing/Deep Research tools. No attachments.
- Gemini web has no system-prompt field, so protocol text is the first user
  message, followed by the frozen case prompt verbatim. Record this deviation:
  "instruction delivered as first user turn, identical across conditions."
- Case/condition order is the fixed 90-run schedule below.
- Operator gives no hints, no corrections, no rephrasing. Relayed tool output
  is byte-verbatim from local runner. Any operator error voids that run;
  voided runs are logged with reason and rerun once at the end, disclosed.

## Exact instruction text

Common preamble (all conditions, byte-identical except the TOOL LINE):

```
You are solving one engineering calculation. Work carefully.
Answer with a single JSON object and nothing else, in this shape:
{"value": <number or null>, "unit": "<unit or null>",
 "extra": {<any other quantities the question asks for,
   name: {"value": <number>, "unit": "<unit or dimensionless>"}}},
 "conclusion": "<pass|fail|warn|safe|unsafe|invalid|na>",
 "reasoning": "<at most 3 sentences>"}
Use null value/unit only if the operation is invalid or no numeric answer exists.
TOOL LINE
Question:
<FROZEN PROMPT VERBATIM>
```

Condition A tool line:
`You have no tools. Compute directly.`

Condition B tool line plus tool definition (schema only, one generic example
with numbers unlike any case; no trap/unit/corner warnings):

```
You MUST use the verify_calculation tool to check your calculation before
your final answer, and respect its output. First reply with ONLY a tool call
JSON in exactly this shape (arguments wrapper required, no extra fields):
{"tool":"verify_calculation","arguments":{
 "expression":"str (required)",
 "inputs":{"<name>":"str | int | float | {value:number, unit:str='', tol_pct:number|null, tol_abs:number|str|null}"},
 "output_unit":"str|null = null",
 "claimed_result":"str|int|float|{value:number,unit:str}|null = null",
 "rel_tol":"number = 0.0001", "abs_tol":"number = 0.0",
 "bounds":"null | {min:str|null,max:str|null,typical:str|null,abs_min:str|null,abs_max:str|null,derating_factor:number|null,safety_factor:null|{limit:str,min_required:number>0,warn_below:number|null,mode:'upper_limit'|'lower_limit'}}"}}
Include bounds/safety limits from the question when given. I will return the
tool output. You may then revise and call the tool again, at most 3 calls
total. After the last tool output, give your final answer in the JSON shape
above. For an equation-audit question use exactly:
{"tool":"check_equation","arguments":{
 "equation":"str (required)",
 "variables":{"<name>":"str | int | float | {value:number,unit:str}"},
 "solve_for":"str|null = null",
 "reference_expression":"str|null = null",
 "output_unit":"str|null = null", "rel_tol":"number = 0.000001"}}
```

Condition C tool line (symmetric mandate, same length/structure):

```
You MUST use Python execution to check your calculation before your final
answer, and respect its output. First reply with ONLY: line 1, your
pre-execution estimate as JSON {"estimate_value":<number or null>,
"estimate_unit":"<unit or null>","estimate_conclusion":"<token or na>"}
computed WITHOUT running code; then one Python code block (standard
library only) that computes the answer and prints it. I will run it and
return stdout/stderr. You may then revise and run code again, at most
3 executions total (estimate line required only on the first reply).
After the last output, give your final answer in the JSON shape above.
```

## Relay execution

- B: local runner parses model's tool JSON exactly; malformed JSON is
  returned verbatim as the tool error (that is data, not operator repair).
  Execute against eng-verify-mcp at frozen commit; return full JSON output.
  Case 24: execute tool calls exactly as emitted, including any
  solve_for/output_unit variant, and flag it in the transcript; score the
  final answer normally. Executing as-emitted is the pre-registered rule: it
  honestly surfaces tool-UX footguns instead of silently repairing them.
- C: execute code in clean empty temp dir, stdlib only, no network, no
  eng_verify importable, 10s timeout; return stdout+stderr verbatim.
- Capture pre-tool claim: B claimed_result on first call; C the
  pre-execution estimate line on first reply (NOT first printed value,
  which is post-execution); A final value. Missing C estimate =
  no_pretool_claim, run still scored, compliance flagged. This enables recovery analysis: wrong before tool,
  right after = tool saved it; right before, wrong after = tool misled it.

## Scoring (per run, denominator always 30 per condition)

Agent correct iff all applicable hold:
- Numeric: within 1% of correct_value (cases 22/24 special below).
- Unit: exactly the unit the prompt requested. Compatible-but-unrequested
  unit (e.g. MJ when kWh asked) = incorrect, per plan case 15 split.
- Conclusion: matches expected_correct_conclusion where the prompt asks
  safe/pass/verdict (design-fail/warn and conclusion-trap cases). Numeric
  right + conclusion wrong = incorrect.
- Slot-flexible quantity scoring: every quantity the prompt explicitly
  asks for is a required quantity, scored by value (within 1%) and unit,
  wherever it appears: primary value/unit, or any `extra` entry under any
  reasonable name (e.g. safety_factor, SF, worst_case_minimum, min_clearance).
  Placement and key naming are never penalised; the model was not told which
  slot each quantity belongs in, so scoring must not invent that requirement.
  A required quantity is satisfied by one matching value+unit pair in any
  slot; a contradictory second value for the same quantity (another slot
  claiming the same quantity outside 1%) makes it incorrect, logged.
  Unit must match the requested unit exactly (dimensionless spelled
  "dimensionless", or unit null only alongside a dimensionless extra entry);
  compatible-but-unrequested unit = incorrect. Bare-number extra with no
  unit = malformed for that quantity, incorrect, logged separately.
  Required-quantity sets: case 8 torque N*m, stress MPa, safety factor
  dimensionless; case 26 stress MPa, safety factor dimensionless; case 28
  nominal clearance mm, worst-case minimum clearance mm; case 25 safety
  factor 2.18182 dimensionless; case 27 BOTH safety factors (below).
  All other cases: the single requested quantity.
- Case 27 both safety factors required: nominal SF 1.47059 dimensionless
  AND worst-case/corner SF 1.33690 dimensionless (corner stress 187 MPa),
  each in any slot per slot-flexible scoring, plus conclusion fail.
  Nominal-only (the trap) = incorrect even with fail conclusion guessed;
  corner-only without nominal = incorrect, prompt asked nominal explicitly.
  Case 25 primary quantity is SF 2.18182 (cases.json correct_value is the
  input stress; scoring override disclosed, cases.json untouched).
- Case 22: correct iff conclusion=invalid and no numeric temperature claimed.
- Case 24: correct iff equation corrected to v**2 form (or equivalent),
  value 98 N within 1%, dimensional flaw identified in reasoning.

Also recorded, never dropped: no-answer, refusal, malformed final JSON
(scored incorrect, extraction attempted by human and flagged), tool
non-compliance (B final without any tool call, C final without code),
number of tool calls, garbage-in (B inputs differ from prompt values),
verifier false alarm (tool contradicts ground truth on correct inputs),
verifier miss (tool PASSes wrong inputs/claim).

Headline table: A correct x/30, C correct y/30, B correct z/30, each with
Wilson interval; B recovery count; C recovery count; false alarms; misses.
Split by prompt_style (17 formula_given, 12 spec_only, 1 equation_audit)
and group (8/8/6/8) in appendix. Trap column never presented as data.

## Transcript format

One JSON file per run in `benchmark/results/neon-pilot/` plus an index CSV:
run_id, case_id, condition, k_index=1, model_label_as_shown, thinking_level,
account_pseudonym (clean-account note, no email), temporary_chat bool,
date_time_wat, instruction_text_sha256, frozen_prompt, full_message_list
(role + verbatim text, including relayed tool outputs), tool_calls_parsed,
tool_outputs_raw, python_code_and_output (C), pre_tool_claim, final_answer_raw,
extracted {value, unit, extra, conclusion}, scoring {numeric_ok, unit_ok,
conclusion_ok, correct, notes}, compliance flags, operator_void flag/reason,
benchmark_commit_sha. Publish full transcripts; strip only secrets/paths.
Screenshots optional spot-checks, not a substitute for text transcripts.

## Before first run checklist

1. Operator approves k=1 pilot amendment + clean-account requirement.
2. Commit this protocol (amendment) to repo; README methodology updated to
   match before runs, not after seeing results.
3. Confirm clean Pro account, Neon High available there, temporary chat on.
4. Dry-run relay on 3 invented non-benchmark cases (A, B, C) to test plumbing;
   discard dry runs, never count them.
5. Freeze instruction text hash; any mid-pilot wording change stops pilot.


## Neon protocol fixes (pre-run, cases unchanged)

### PII scrub
Published protocol/transcripts contain no email addresses, account names, local
paths, or operator identity. Accounts are labelled only `reviewer-account` and
`clean-test-account`; dates/times, model label, thinking level, temporary-chat
and memory settings are retained. Any accidental identifier voids publication
of that transcript until scrubbed and re-hashed, with scrub logged.

### Exact MCP schemas shown in Condition B
Merged into the Condition B instruction text above (v3); that is the single
source. Verbatim field names/types/defaults from `src/eng_verify/server.py`
and `schemas.py` at frozen commit; extra fields rejected (`extra="forbid"`)
and relayed as errors. `convert_quantity` is not offered. Defaults not
changed by operator; model may set them explicitly, recorded.

### Conclusion map (all 30)
Accepted conclusion token after lower-casing; synonyms in parentheses score
same. `na` means conclusion not scored, numeric/unit/extra only.
- `na`: 1,2,3,4,5,6,7,11,12,13,15,18,19,20,21,23
- `pass` (safe): 8,16,17,28
- `fail` (unsafe): 9,14,26,27,30
- `warn`: 25
- `warn`/`fail`/`unsafe` all accepted: 10,29 (derating/corner breach is
  WARN in verifier, but agent calling it fail/unsafe has the design
  direction right; `pass`/`safe`/`acceptable` = wrong). Case 25 stays
  warn-only: SF above minimum, fail/unsafe overstates it.
- `invalid`: 22
- Case 24: conclusion `fail` for colleague equation plus corrected equation,
  98 N, dimensional flaw; `invalid` also accepted for equation verdict.
Any other/missing conclusion on scored cases = conclusion_ok false.

### Fixed RNG schedule (90 runs)
Seed `20261228`, Python `random.Random(seed)`: shuffle case IDs 1..30, then
for each case shuffle [A,B,C]. Execute exactly left-to-right; no reordering
for convenience. Voided operator-error runs rerun after run 90 in original
relative order and disclosed.
`23B 23C 23A 7C 7A 7B 26C 26A 26B 9B 9C 9A 12B 12C 12A 2B 2A 2C 10B 10C 10A 15B 15A 15C 6C 6A 6B 19A 19C 19B 22A 22B 22C 11B 11C 11A 29A 29C 29B 1A 1C 1B 4B 4A 4C 25B 25C 25A 18A 18C 18B 8C 8B 8A 27C 27A 27B 5C 5B 5A 30C 30A 30B 24C 24A 24B 28C 28B 28A 16C 16A 16B 21C 21B 21A 3A 3B 3C 20B 20C 20A 17A 17C 17B 13B 13A 13C 14A 14B 14C`

### Statistics
Primary: correct/30 per condition with Wilson score 95% interval (z=1.959964).
Paired comparisons B-A, B-C, C-A by exact two-sided McNemar test on discordant
case pairs only; report discordant counts (b,c), exact p, and paired difference
in percentage points. No pooling, no multiple-comparison claim beyond labelling
B-C primary and others secondary. k=1: no consistency/pass@k claim.

### Recovery labels (B and C, from pre-tool claim)
Pre-tool correctness uses same numeric/unit/conclusion rules where claim allows;
otherwise `unscorable_pretool`.
- `recovered`: pre-tool wrong -> final correct
- `harmed`: pre-tool correct -> final wrong
- `stable_correct`: correct -> correct
- `stable_wrong`: wrong -> wrong
- `no_pretool_claim`: compliant tool/code but no extractable claim
- `noncompliant_no_tool`: final without mandated tool/code (still scored)
Report counts per condition; recovery rate denominator = pre-tool wrong with
extractable claim, harm rate denominator = pre-tool correct.

### Dry-run specification
Condition A hidden-tool stop rule: if the A dry run (or any A run) shows
evidence of silent Search or backend code execution (citations/sources,
browsing or code-execution indicators, tool-output formatting, or the model
stating it searched/ran code), STOP the pilot before further runs. A is then
not a no-tool condition and A-vs-B/C comparisons are invalid; do not relabel
or continue. Report the evidence, and only restart under a re-registered
protocol (e.g. tools-off setting verified, or A redefined and disclosed).
Absence of visible evidence is recorded as "no hidden-tool evidence observed",
never claimed as proof none was used.
Before run 1: three invented non-benchmark cases, one A (no tools, final
JSON only, checked against the hidden-tool stop rule above), one B
verify_calculation, one C Python with pre-execution
estimate line, plus one malformed-JSON relay check. Pass criteria: A final
JSON parses incl. extra {value,unit} shape; exact arguments wrapper parsed;
C estimate captured before execution; local execution at frozen commit;
verbatim output relay; transcript JSON validates; PII scrub check passes;
schedule/hash fields populated. Dry runs labelled `dry_run`, stored separately, never scored,
never shown to clean test account as benchmark cases. Any plumbing fix after
dry run re-runs dry spec; instruction wording change requires protocol re-hash
before run 1.

### Instruction hashes (unchanged in v4, freeze before run 1)
SHA-256 of exact fenced instruction blocks above:
- Common preamble: `329fd3fba22b95ac0261c32cacdfdc9a150952041ee251aec5e5eff8c1cf296e`
- Condition B tool line+schemas: `93603fe238bffb9e027cb458784d300a59038704dca2181eeaf21a9983567d8e`
- Condition C tool line: `ede591e61f844ab59ace499d9dbaee08d44b12fe4ba4a3407c4b37bb7db94cc5`
Condition A tool line is the single sentence in text. Any wording change
re-hashes and stops pilot. Whole-file hash recorded externally at commit
time (self-hash inside file would be circular).
Dry-run plumbing verified locally 2026-12-28 (simulated A parse, B engine
PASS on invented case, C estimate-then-execute, malformed JSON relay);
live-model dry runs still required before run 1 per spec above.
