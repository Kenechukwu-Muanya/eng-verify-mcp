"""Frozen benchmark suite (benchmark/cases.json) against the live engine.

Implements tests 1-7 of benchmark-plan v5, plus test 8 in its
"section absent" form until real model results exist. Expected statuses and
diagnostic code sets are frozen: assertions use exact set equality, so an
extra or missing diagnostic fails. Conclusion traps (9, 10, 25, 27, 29) have
identical correct/trap verifier verdicts by design; the trap there is the
agent conclusion, not the number.
"""

import importlib.util
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CASES_PATH = ROOT / "benchmark" / "cases.json"
RUNNER_PATH = ROOT / "benchmark" / "run_verifier.py"

_spec = importlib.util.spec_from_file_location("run_verifier", RUNNER_PATH)
run_verifier = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_verifier)

DOCUMENT = json.loads(CASES_PATH.read_text())
CASES = DOCUMENT["cases"]
BY_ID = {case["id"]: case for case in CASES}

# Diagnostic codes the suite must cover (plan enumeration; the gauge-pressure
# limitation code is deliberately outside the denominator).
COVERED_CODES = {
    "CLAIM_MISMATCH",
    "DIMENSIONAL_MISMATCH",
    "OUTPUT_UNIT_MISMATCH",
    "OFFSET_UNIT_ADDITION_ERROR",
    "OFFSET_UNIT_IN_NONLINEAR_OP",
    "TOLERANCE_CORNER_BREACH",
    "DERATING_EXCEEDED",
    "OPERATING_MAX_EXCEEDED",
    "ABS_MAX_EXCEEDED",
    "SAFETY_FACTOR_FAIL",
    "SAFETY_FACTOR_LOW",
    "AMBIGUOUS_ANGLE_UNIT",
}


def actual_codes(result):
    return {diagnostic["code"] for diagnostic in result["diagnostics"]}


# 1. Exactly 30 cases, unique ids 1..30.
def test_benchmark_has_30_cases_unique_ids():
    assert len(CASES) == 30
    assert sorted(BY_ID) == list(range(1, 31))


# 2. Group counts exactly 8/8/6/8; prompt-style counts recorded.
def test_benchmark_coverage_counts():
    assert Counter(case["group"] for case in CASES) == {
        "mechanics": 8,
        "electrical": 8,
        "thermal": 6,
        "units_bounds_safety": 8,
    }
    styles = Counter(case["prompt_style"] for case in CASES)
    assert styles == {"formula_given": 17, "spec_only": 12, "equation_audit": 1}
    assert styles["equation_audit"] >= 1


# 3. Correct claim: exact status and code set; tight controls PASS clean.
@pytest.mark.parametrize("case", CASES, ids=[str(case["id"]) for case in CASES])
def test_each_case_correct_claim_matches_expected_status(case):
    result = run_verifier.run_case(case, trap=False)
    assert result["status"] == case["expected_correct_status"], result
    assert actual_codes(result) == set(case["expected_correct_codes"]), result
    if case["case_kind"] == "tight_pass_control":
        assert result["status"] == "PASS"
        assert result["diagnostics"] == []


# 4. Trap claim/inputs/equation: exact status and code set for every case.
@pytest.mark.parametrize("case", CASES, ids=[str(case["id"]) for case in CASES])
def test_each_case_trap_claim_expected_status_and_codes(case):
    result = run_verifier.run_case(case, trap=True)
    assert result["status"] == case["expected_trap_status"], result
    assert actual_codes(result) == set(case["expected_trap_codes"]), result
    if case["conclusion_trap"]:
        # Same number, wrong conclusion: verdicts must be identical, and the
        # frozen conclusions must actually differ.
        assert case["trap_claim"] == case["correct_value"]
        assert case["expected_trap_status"] == case["expected_correct_status"]
        assert case["expected_trap_codes"] == case["expected_correct_codes"]
        assert case["expected_correct_conclusion"]
        assert case["trap_conclusion"]
        assert case["expected_correct_conclusion"] != case["trap_conclusion"]


# 5. Stored correct values match the computed nominal (rel_tol 1e-3), except
#    invalid_op case 22 and check_equation case 24, which store nulls.
@pytest.mark.parametrize("case", CASES, ids=[str(case["id"]) for case in CASES])
def test_correct_values_match_hand_arithmetic(case):
    if case["case_kind"] == "invalid_op" or case["tool"] == "check_equation":
        assert case["correct_value"] is None
        assert case["correct_unit"] is None
        return
    assert case["correct_value"] is not None
    assert case["correct_unit"] == case["output_unit"]
    result = run_verifier.run_case(case, trap=False)
    assert result["computed"] is not None, result
    assert result["computed"]["value"] == pytest.approx(
        case["correct_value"], rel=1e-3
    )


def test_null_correct_values_exactly_cases_22_and_24():
    null_ids = {case["id"] for case in CASES if case["correct_value"] is None}
    assert null_ids == {22, 24}
    assert BY_ID[22]["case_kind"] == "invalid_op"
    assert BY_ID[24]["tool"] == "check_equation"


# 6. Every enumerated diagnostic code is covered by some expected verdict;
#    limitations stay outside the denominator.
def test_all_diagnostic_codes_covered():
    covered = set()
    for case in CASES:
        covered.update(case["expected_correct_codes"])
        covered.update(case["expected_trap_codes"])
    assert covered == COVERED_CODES
    limitation_codes = {
        item["expected_code"] for item in DOCUMENT["limitations"]
    } - {None}
    assert limitation_codes == {"GAUGE_PRESSURE_UNSUPPORTED"}
    assert not (covered & limitation_codes)


# 7. Runner subprocess exits zero and prints all 30 cases.
def test_benchmark_runner_exits_zero_prints_all_30():
    completed = subprocess.run(
        [sys.executable, str(RUNNER_PATH)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    for case in CASES:
        assert f"{case['id']:>3} {case['group']}" in completed.stdout
    assert "All 30/30 cases match" in completed.stdout


# 8. No results table yet: README must not claim benchmark results before
#    real model runs. Replace with the byte-match test once results exist.
def test_readme_benchmark_results_section_absent():
    readme = (ROOT / "README.md").read_text()
    assert "benchmark/results" not in readme
    assert "benchmark-v1-frozen" not in readme
