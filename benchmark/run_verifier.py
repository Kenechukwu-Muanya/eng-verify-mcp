"""Offline runner for the frozen 30-case benchmark in cases.json.

Runs every case twice through eng_verify: once with the correct claim and
once with the trap claim/inputs/equation, then compares status and the exact
set of diagnostic codes against the frozen expectations. Prints a table and
exits nonzero on any mismatch. Stdlib plus the eng_verify package only.

Semantics (see cases.json description):
- trap_inputs, when non-null, is a partial override merged over inputs.
- trap_claim_unit null means correct_unit; trap_output_unit null means
  output_unit; trap_equation, when non-null, replaces expression verbatim.
- claimed_result is the nominal expression value; tolerance corners and
  design conclusions are scored separately. Conclusion traps therefore have
  identical correct/trap verifier verdicts by design.
- check_equation cases run with no solve_for and no output_unit: for case 24
  those variants emit OUTPUT_UNIT_MISMATCH or PASS instead of the frozen
  DIMENSIONAL_MISMATCH verdict.

Run from the project root, either installed or straight from a checkout:

    python benchmark/run_verifier.py
"""

import json
import sys
from pathlib import Path

try:
    from eng_verify import check_equation, verify_calculation
except ImportError:  # running from a bare checkout without installing
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from eng_verify import check_equation, verify_calculation

CASES_PATH = Path(__file__).resolve().parent / "cases.json"


def load_cases(path=CASES_PATH):
    document = json.loads(Path(path).read_text())
    return document["cases"]


def _merged_inputs(case, trap):
    inputs = dict(case["inputs"])
    if trap and case["trap_inputs"]:
        inputs.update(case["trap_inputs"])
    return inputs


def run_case(case, trap=False):
    """Run one case variant (correct claim, or trap when trap=True)."""
    inputs = _merged_inputs(case, trap)
    if case["tool"] == "check_equation":
        equation = case["trap_equation"] if trap and case["trap_equation"] else case["expression"]
        return check_equation(equation, inputs)
    if trap:
        output_unit = case["trap_output_unit"] or case["output_unit"]
        claim_value = case["trap_claim"]
        claim_unit = case["trap_claim_unit"] or case["correct_unit"]
    else:
        output_unit = case["output_unit"]
        claim_value = case["correct_value"]
        claim_unit = case["correct_unit"]
    claimed = None if claim_value is None else f"{claim_value!r} {claim_unit}"
    return verify_calculation(
        case["expression"],
        inputs,
        output_unit=output_unit,
        claimed_result=claimed,
        bounds=case["bounds"],
    )


def codes(result):
    return {diagnostic["code"] for diagnostic in result["diagnostics"]}


def _format_codes(code_set):
    return ",".join(sorted(code_set)) if code_set else "-"


def main(argv=None):
    path = Path(argv[0]) if argv else CASES_PATH
    cases = load_cases(path)
    mismatches = []
    if len(cases) != 30:
        mismatches.append(f"expected 30 cases, found {len(cases)}")
    print(f"{'id':>3} {'group':<20} {'correct':<28} {'trap':<38} result")
    for case in cases:
        row_ok = True
        cells = {}
        for trap, label in ((False, "correct"), (True, "trap")):
            result = run_case(case, trap=trap)
            expected_status = case[f"expected_{label}_status"]
            expected_codes = set(case[f"expected_{label}_codes"])
            actual_codes = codes(result)
            if result["status"] != expected_status or actual_codes != expected_codes:
                row_ok = False
                mismatches.append(
                    f"case {case['id']} {label}: expected {expected_status} "
                    f"{sorted(expected_codes)}, got {result['status']} "
                    f"{sorted(actual_codes)}"
                )
            cells[label] = f"{result['status']}[{_format_codes(actual_codes)}]"
        print(
            f"{case['id']:>3} {case['group']:<20} {cells['correct']:<28} "
            f"{cells['trap']:<38} {'OK' if row_ok else 'MISMATCH'}"
        )
    if mismatches:
        print(f"\n{len(mismatches)} mismatch(es):")
        for mismatch in mismatches:
            print(f"  {mismatch}")
        return 1
    print(f"\nAll {len(cases)}/30 cases match frozen correct and trap verdicts.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
