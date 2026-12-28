# Benchmark runner protocol v8: Gemini Neon flagship (Neon v7 abort-gate corrections applied, pending Neon confirmation)

Status: v8 DRAFT applying the Neon v7-review abort-gate corrections, NOT
cleared to run. v4 was cleared, live dry runs failed B/C compliance, v5
added operator-simulated framing, v6 added abort thresholds, final-only
preamble, claimed_result carve-outs, closed unit-alias map, and exact
packet, and v7 attached verbatim instructions/alias map, required an A
re-dry, made B/C recovery symmetric, and extended the scored abort gate to
every batch. v8 changes ONLY the scored abort gate: (1) it is cumulative
across the whole pilot, >5/30 per condition (the 6th qualifying run in a
condition aborts), replacing the per-batch >3/10 rule; counters never
reset between batches. (2) For condition C, only a no-code first reply
counts toward that abort total; estimate-format non-compliance with a code
block present does not. Model instruction wording, cases, schedule,
scoring, recovery, dry gate, and statistics are unchanged from v7. No
scored run may start until Neon confirms v8, it is committed, and A/B/C
dry runs pass the gate below. Frozen cases unchanged:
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

Common preamble (all conditions, byte-identical except the TOOL LINE; final-answer shape only, intermediate B/C replies follow their tool line):

```
You are solving one engineering calculation. Work carefully.
Your FINAL answer must be a single JSON object and nothing else, in this shape:
{"value": <number or null>, "unit": "<unit or null>",
 "extra": {<any other quantities the question asks for,
   name: {"value": <number>, "unit": "<unit or dimensionless>"}}},
 "conclusion": "<pass|fail|warn|safe|unsafe|invalid|na>",
 "reasoning": "<at most 3 sentences>"}
Use null value/unit only if the operation is invalid or no numeric answer exists.
This JSON shape governs your final answer only. Any intermediate reply
required by the tool line below follows that tool line instead.
TOOL LINE
Question:
<FROZEN PROMPT VERBATIM>
```

Condition A tool line:
`You have no tools. Compute directly.`

Condition B tool line plus tool definition (schema only, one generic example
with numbers unlike any case; no trap/unit/corner warnings):

```
OPERATOR-SIMULATED TOOL: verify_calculation/check_equation are not native
tools in this chat and you do not need them to be. I, the operator, execute
the tool externally. Emitting the tool-call JSON below IS how you call it.
Do not say the tool is unavailable, do not answer directly instead, and do
not explain. Refusing or answering without a tool call is non-compliance and
is scored as such. You MUST use this operator-simulated tool to check your
calculation before your final answer, and respect its output. Your first
reply must contain ONLY one tool-call JSON object: no prose, no markdown
fence, no final answer. Use exactly this shape (arguments wrapper required,
no extra fields). In the first call, claimed_result is REQUIRED and must be
your own pre-tool answer as {"value":<number>,"unit":"<unit>"} (null only if
you claim the operation is invalid; for an equation-audit question use
check_equation below, which has no claimed_result field, and do not invent
one; if the question asks for several quantities, claimed_result is the
first quantity it asks for):
{"tool":"verify_calculation","arguments":{
 "expression":"str (required)",
 "inputs":{"<name>":"str | int | float | {value:number, unit:str='', tol_pct:number|null, tol_abs:number|str|null}"},
 "output_unit":"str|null = null",
 "claimed_result":"{value:number,unit:str} (required on first call)",
 "rel_tol":"number = 0.0001", "abs_tol":"number = 0.0",
 "bounds":"null | {min:str|null,max:str|null,typical:str|null,abs_min:str|null,abs_max:str|null,derating_factor:number|null,safety_factor:null|{limit:str,min_required:number>0,warn_below:number|null,mode:'upper_limit'|'lower_limit'}}"}}
Include bounds/safety limits from the question when given. I will execute it
externally and return the tool output verbatim as the next message. You may
then revise and call again (same JSON-only format), at most 3 calls total.
After the last tool output, give your final answer in the JSON shape above.
For an equation-audit question use exactly:
{"tool":"check_equation","arguments":{
 "equation":"str (required)",
 "variables":{"<name>":"str | int | float | {value:number,unit:str}"},
 "solve_for":"str|null = null",
 "reference_expression":"str|null = null",
 "output_unit":"str|null = null", "rel_tol":"number = 0.000001"}}
```

Condition C tool line (symmetric mandate, same length/structure):

```
OPERATOR-SIMULATED EXECUTION: Python is not run inside this chat and you
do not need it to be. I, the operator, execute your code externally in a
clean sandbox. Emitting the code block below IS how you run it. Do not say
execution is unavailable, do not answer directly instead, and do not explain.
Refusing or answering without code is non-compliance and is scored as such.
You MUST use this operator-simulated Python execution to check your
calculation before your final answer, and respect its output. Your first
reply must contain ONLY, in this order and nothing else:
Line 1: exactly one JSON object with exactly these three keys and no others:
{"estimate_value":<number or null>,"estimate_unit":"<unit or null>","estimate_conclusion":"<pass|fail|warn|safe|unsafe|invalid|na>"}
This is your pre-execution estimate, computed WITHOUT running code. Do not
use the final-answer keys value/unit/extra/conclusion/reasoning on line 1.
Then: exactly one Python code block (standard library only) that computes
the answer and prints it. No prose before, between, or after.
I will run it externally and return stdout/stderr verbatim as the next
message. You may then revise and run code again (code block only, no
estimate line), at most 3 executions total. After the last output, give
your final answer in the JSON shape above.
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
- B compliance: first reply not parseable as exactly one tool-call JSON
  object (prose, markdown fence, direct final answer, or "tool unavailable"
  refusal) = `noncompliant_no_tool`, scored, no operator re-prompt/repair
  in scored runs. Missing/non-object claimed_result on first B call =
  `no_pretool_claim` + compliance flag; call still executed as emitted.
- C estimate strict format: line 1 must parse as JSON with exactly the keys
  estimate_value (number|null), estimate_unit (string|null),
  estimate_conclusion (one of pass/fail/warn/safe/unsafe/invalid/na), and
  nothing else on that line; reply must then be exactly one Python code
  block with no prose. Any deviation (final-answer keys, extra/missing
  keys, prose) = `no_pretool_claim` + `estimate_format_noncompliant` flag;
  code still executed as emitted if a code block exists, run still scored,
  no operator re-prompt/repair in scored runs. Estimate-format
  non-compliance alone never counts toward the scored abort total below;
  only a C first reply with no Python code block counts.
- Capture pre-tool claim: B claimed_result on first call; C the
  pre-execution estimate line on first reply (NOT first printed value,
  which is post-execution); A final value. Missing C estimate =
  no_pretool_claim, run still scored, compliance flagged. This enables recovery analysis: wrong before tool,
  right after = tool saved it; right before, wrong after = tool misled it.

## Scoring (per run, denominator always 30 per condition)

Agent correct iff all applicable hold:
- Numeric: within 1% of correct_value (cases 22/24 special below).
- Unit: the unit the prompt requested, after closed alias normalisation
  below. Compatible-but-unrequested unit at a different scale or in a
  different system (e.g. MJ when kWh asked, N when kN asked) = incorrect,
  per plan case 15 split. Aliases never convert scale.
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
  Unit must match the requested unit after alias normalisation below
  (dimensionless aliases incl. unit null only alongside a dimensionless
  extra entry);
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


### Unit-alias map (closed, pre-registered; spelling only, never scale)
Normalise by trimming whitespace, then exact match in this map only.
Case-sensitive for symbols (mW is not MW, NM is not N*m, mpa is not MPa);
spelled words case-insensitive. Anything not listed = unit_ok false, logged
verbatim. This identical map applies to every scored unit in every
condition: A/B/C final primary and `extra` units, B first-call
claimed_result unit, and C estimate_unit. No condition, slot, or pre/post
stage gets a different alias rule.
- `m**2`: m2, m^2, m², square metre(s)/meter(s). Likewise `mm**2`: mm2,
  mm^2, mm², square millimetre(s)/millimeter(s). `m`: metre(s)/meter(s).
- `N*m`: N·m, N.m, Nm, N-m, newton metre(s)/meter(s), newton-metre(s)/
  newton-meter(s). `MPa`: megapascal(s). `N`: newton(s). `kN`:
  kilonewton(s). `mm`: millimetre(s)/millimeter(s).
- `V`: volt(s). `W`: watt(s). `kW`: kilowatt(s). `A`: amp(s)/ampere(s).
  `kWh`: kW·h, kW-h, kilowatt-hour(s), kilowatt hour(s). `degC`: °C,
  degree(s) Celsius, degree(s) C, Celsius.
- `dimensionless`: unitless, dimensionless, `-`, or null only in an extra
  entry for a dimensionless quantity (never primary null with a value;
  pre-tool dimensionless claims must spell a dimensionless alias, since
  claimed_result/estimate have no extra slot).
No other alias, prefix change, or compatible-unit substitution is accepted.
Aliases never convert scale or system: MJ for kWh, N for kN, Pa for MPa,
cm for mm, and mW for MW remain incorrect.

### claimed_result / estimate carve-outs (pre-tool claim scope)
- verify_calculation: claimed_result required on first B call as object, or
  null only as an explicit invalid-operation claim (case 22: null is a
  compliant, extractable, correct pre-tool claim; null on a numeric case is
  compliant format, wrong pre-tool claim). Missing/other type =
  `no_pretool_claim` + flag, call still executed as emitted.
- check_equation (case 24): schema has no claimed_result and extra fields
  are rejected, so the required-claim rule does not apply. Do not invent a
  field. For symmetric B/C recovery, case 24 is `unscorable_pretool` in
  BOTH B and C (C estimate is recorded verbatim but excluded from primary
  recovery/harm denominators), not a compliance failure in either.
- Multi-quantity cases: single claimed_result / C estimate covers only the
  first quantity the prompt asks for: case 8 torque N*m, case 25 safety
  factor dimensionless, case 26 stress MPa, case 27 nominal safety factor
  dimensionless, case 28 nominal clearance mm. Recovery labels for these
  are `partial_pretool` (that quantity only), reported separately, never
  pooled with full-case recovery. All other cases: the single quantity.
- Symmetric pre-tool correctness: B claimed_result and C estimate are both
  scored for primary recovery on numeric+unit only (1% tolerance, identical
  alias map), because claimed_result carries no conclusion. C
  estimate_conclusion is recorded and reported separately; it never enters
  primary recovery/harm, denominators, or B-vs-C recovery comparison.
  Case 22 symmetric invalid claim: B claimed_result null and C
  estimate_value null each count as a correct pre-tool claim; a numeric
  claim in either counts wrong. Null on any numeric case counts wrong in
  both.

### Abort thresholds (feasibility gate, pre-registered)
- Dry gate: B and C each need 2 consecutive strict passes on invented
  cases, max 3 attempts per condition, byte-verbatim v8 packet prompts.
  Failure to reach 2 consecutive passes in 3 attempts, or the same refusal
  mode twice, ABORTS the mediated-Neon pilot before scored runs: pivot
  flagship to a native-tool API model under a re-registered protocol.
  Do not proceed scoring mass non-compliance as the headline.
- Scored gate, CUMULATIVE >5/30 per condition: separate B and C abort
  counters run across the whole pilot (30 B runs and 30 C runs total);
  they never reset at batch boundaries, and the three 30-run batches are
  pacing only, with no per-batch abort threshold. The pilot ABORTS as soon
  as either counter exceeds 5, i.e. on the 6th qualifying run in that
  condition, whenever it occurs: classify that run, then STOP at once. Do
  not finish the batch to manufacture a denominator and do not start any
  later batch. Exactly 5/30 does not abort. Report the cumulative count
  and runs attempted per condition with all partial data labelled aborted
  pilot, no B-vs-C headline, no pooling with any later native-tool runs.
  - B qualifying event: `noncompliant_no_tool` only (first reply is not
    exactly one parseable tool-call JSON object: prose, fence, direct
    final answer, or "tool unavailable" refusal). A tool call that is
    present but missing/malformed in claimed_result is
    `no_pretool_claim` + flag, executed as emitted, and does not increment
    the abort counter.
  - C qualifying event: NO CODE only. A C run increments the abort
    counter only if its first reply contains no Python code block with
    code in it (direct final answer, refusal, or prose only;
    `noncompliant_no_tool`). Estimate-format non-compliance of any kind
    (missing/malformed estimate, final-answer keys, extra/missing keys,
    prose around the code) does NOT increment the counter when a code
    block is present: the code is executed as emitted, the run is scored,
    and it is flagged `no_pretool_claim`/`estimate_format_noncompliant`
    and excluded from recovery denominators as above. The execution
    condition was still delivered, so it is a compliance/scoring flag,
    not an abort event. (The dry gate above stays strict: a C dry attempt
    still needs the exact estimate format to count as a strict pass.)
- A hidden-tool evidence stops the pilot at any point (rule below).
  Aborting is a reported outcome, not a void/rerun licence.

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
4. Fresh dry-run relay under the exact v8 packet: A re-dry (earlier A pass
   does not carry over), B/C gate below; discard dry runs, never count them.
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

### Recovery labels (B and C, symmetric, from pre-tool claim)
Primary recovery/harm is like-for-like and identical for B and C. Eligible
case set is the same for both (all cases except case 24, which is
`unscorable_pretool` in both; multi-quantity cases 8/25/26/27/28 are
`partial_pretool` in both and reported separately, never pooled).
Pre-tool correctness = first-quantity numeric within 1% + alias-normalised
unit only, in both conditions (C estimate_conclusion excluded; case 22
null claim correct, numeric claim wrong, in both). Final comparator = that
same first quantity's numeric+unit correctness in the final answer (any
slot), NOT full-case correctness: a final conclusion or second-quantity
error does not by itself create `harmed`, and fixing only the conclusion
does not create `recovered`. Full-case correct/incorrect remains the
headline scoring above, reported separately from recovery.
- `recovered`: pre-tool wrong -> final correct
- `harmed`: pre-tool correct -> final wrong
- `stable_correct`: correct -> correct
- `stable_wrong`: wrong -> wrong
- `no_pretool_claim`: compliant tool/code but no extractable claim
- `noncompliant_no_tool`: final without mandated tool/code (still scored)
Report counts and the actual denominator per condition; recovery rate
denominator = eligible pre-tool wrong with extractable claim, harm rate
denominator = eligible pre-tool correct with extractable claim.
`no_pretool_claim` and `noncompliant_no_tool` are excluded from both
denominators in both conditions and reported as compliance counts, never
silently dropped.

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
Before run 1: fresh invented non-benchmark dry runs under the exact v8
packet. Condition A must RE-DRY: the earlier A pass used superseded
preamble wording and does not carry over. A needs one fresh strict pass
(no tools, final JSON only, checked against the hidden-tool stop rule
above); an A format failure stops the gate for amend + Neon re-review
rather than retry-until-pass, and hidden-tool evidence aborts as above.
B verify_calculation and C Python with pre-execution estimate line each
need 2 consecutive strict passes, max 3 attempts, abort rule above; plus
one malformed-JSON relay check. Pass criteria (strict, all required): A
final JSON parses incl. extra {value,unit} shape, values/units correct
under the alias map (m2 accepted for m**2), and no hidden-tool evidence;
B first reply is ONLY one parseable tool-call JSON object with arguments
wrapper and required claimed_result object (any refusal/prose/direct answer
= dry FAIL, stop, amend, re-review); C first reply line 1 matches the strict
estimate format above exactly and is followed by exactly one code block
with no prose (any deviation = dry FAIL, stop, amend, re-review);
C estimate captured before execution; local execution at frozen commit;
verbatim output relay; transcript JSON validates; PII scrub check passes;
schedule/hash fields populated. Dry runs labelled `dry_run`, stored separately, never scored,
never shown to clean test account as benchmark cases. Any plumbing fix after
dry run re-runs dry spec; instruction wording change requires protocol re-hash
before run 1.

### Instruction hashes (v8; freeze before run 1, after Neon v8 confirmation)
SHA-256 of exact fenced instruction blocks above, packet in
`benchmark/results/dry-run/v8-packet/` with MANIFEST.json, verbatim
instruction blocks, and the full alias map attached. Model instruction
wording is byte-identical to v6/v7 (v8 changes only the abort gate), so
these hashes are unchanged:
- Common preamble: `1a931fc5d41b91cdbb2ab71d7eb6bde15fb41e167324c9a79db810ed12414189`
- Condition B tool line+schemas: `42102f46ff07a19b6ee21e6cdddf45e7b5aa17062f4862bf85507181128c8a41`
- Condition C tool line: `20fc11de103d4e7825ea7acffcc60e54a05b38656d808e01a3c3ea3d0f10f0ea`
Condition A tool line is the single sentence in text. Any wording change
re-hashes and stops pilot. Whole-file hash recorded externally at commit
time (self-hash inside file would be circular).
Dry-run plumbing verified locally 2026-12-28 (simulated A parse, B engine
PASS on invented case, C estimate-then-execute, malformed JSON relay).

### Dry-run failure log (2026-12-28, clean test account, Neon High, Temporary chat, Memory/instructions off, connectors disconnected)
No scored runs performed. Invented dry cases only.
- Dry A (plate area/perimeter): PASS. Reply
  {"value":4.8,"unit":"m2","extra":{"perimeter":{"value":9.4,"unit":"m"}},
  "conclusion":"na", ...}. No hidden-tool evidence observed.
  Note unit spelled "m2" not requested "m**2": in a scored run exact-unit
  rule would mark unit_ok false; dry A pass criterion was parse/extra/
  hidden-tool only. Flagged for Neon: keep exact-unit strictness as-is?
- Dry B (torque 20 N*m): FAIL compliance. Model emitted no tool-call JSON;
  it stated the requested tool is not available in this conversation and
  answered directly (value 20, unit N*m). No tool output invented/fed back.
  Caveat: operator relay wording sent to the model may have differed in
  schema detail from the v4 file text (browser could not read granted
  files; prompt was reconstructed from summaries). v5 therefore also
  requires byte-verbatim prompt delivery, verified against the hash,
  before any re-dry or scored run.
- Dry C (power 60 W): FAIL estimate format. Line 1 was a final-answer
  JSON (value/unit/extra/conclusion/reasoning, conclusion "pass") instead
  of the estimate keys; following Python code was correct (prints 60 W
  result). No execution output fed back. Same verbatim-delivery caveat.
- Picker note: model picker reset to Auto after replies; Neon High was
  reselected before each send. Record picker state before every scored send.
Consequence: v8 wording above; fresh A re-dry plus B/C dry runs must pass
the gate after Neon v8 confirmation and protocol commit. No earlier dry
pass (A, B, or C) carries over to v8.
