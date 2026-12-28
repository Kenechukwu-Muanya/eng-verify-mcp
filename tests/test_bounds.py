"""Bounds, derating, safety-factor, claim, and tolerance-fallback tests.

Semantics under test: FAIL for nominal breach of operating bounds, breach
of absolute bounds, safety factor below the required minimum, and claim
mismatch; WARN for derating exceeded, tolerance corners breaching
operating bounds, and safety factor below the warn threshold.
"""

import pytest

from eng_verify import verify_calculation


def codes(result):
    return {d["code"] for d in result["diagnostics"]}


def value(result):
    assert result["computed"] is not None, result
    return result["computed"]["value"]


# ---------------------------------------------------------------------------
# Operating and absolute bounds
# ---------------------------------------------------------------------------


def test_operating_max_nominal_breach_fails():
    result = verify_calculation("P", {"P": "10 W"}, output_unit="W", bounds={"max": "5 W"})
    assert result["status"] == "FAIL"
    assert result["bounds_check"]


def test_operating_min_nominal_breach_fails():
    result = verify_calculation("V", {"V": "2.9 V"}, output_unit="V", bounds={"min": "3.0 V"})
    assert result["status"] == "FAIL"
    assert result["bounds_check"]


def test_within_operating_bounds_passes():
    result = verify_calculation(
        "P",
        {"P": "4 W"},
        output_unit="W",
        bounds={"min": "1 W", "max": "5 W", "typical": "4 W"},
    )
    assert result["status"] == "PASS"


def test_abs_min_breach_fails():
    result = verify_calculation(
        "T",
        {"T": "-50 degC"},
        output_unit="degC",
        bounds={"abs_min": "-40 degC"},
    )
    assert result["status"] == "FAIL"
    assert result["bounds_check"]


def test_abs_max_breach_fails_with_code():
    result = verify_calculation(
        "T",
        {"T": "160 degC"},
        output_unit="degC",
        bounds={"max": "125 degC", "abs_max": "150 degC"},
    )
    assert result["status"] == "FAIL"
    assert "ABS_MAX_EXCEEDED" in codes(result)


def test_margins_and_utilization_reported_when_max_exists():
    result = verify_calculation("P", {"P": "4 W"}, output_unit="W", bounds={"max": "5 W"})
    assert result["status"] == "PASS"
    bounds_check = result["bounds_check"]
    assert bounds_check
    keys = [str(k).lower() for k in bounds_check]
    assert any("margin" in k for k in keys), bounds_check
    assert any("util" in k for k in keys), bounds_check
    for key, val in bounds_check.items():
        if "margin" in str(key).lower() or "util" in str(key).lower():
            assert isinstance(val, (int, float)), (key, val)


# ---------------------------------------------------------------------------
# Derating
# ---------------------------------------------------------------------------


def test_derating_exceeded_warns_but_does_not_fail():
    # 0.9 W nominal is inside the 1 W operating max but above the
    # 0.8 * 1 W derated limit.
    result = verify_calculation(
        "P",
        {"P": "0.9 W"},
        output_unit="W",
        bounds={"max": "1 W", "derating_factor": 0.8},
    )
    assert result["status"] == "WARN"
    assert "DERATING_EXCEEDED" in codes(result)


def test_within_derated_limit_passes():
    result = verify_calculation(
        "P",
        {"P": "0.7 W"},
        output_unit="W",
        bounds={"max": "1 W", "derating_factor": 0.8},
    )
    assert result["status"] == "PASS"
    assert "DERATING_EXCEEDED" not in codes(result)


# ---------------------------------------------------------------------------
# Safety factor
# ---------------------------------------------------------------------------


def test_safety_factor_below_warn_below_warns():
    # SF = 240 / 100 = 2.4: above the 1.5 minimum, below warn_below=3.0.
    result = verify_calculation(
        "sigma",
        {"sigma": "100 MPa"},
        output_unit="MPa",
        bounds={
            "safety_factor": {
                "limit": "240 MPa",
                "min_required": 1.5,
                "warn_below": 3.0,
                "mode": "upper_limit",
            }
        },
    )
    assert result["status"] == "WARN"
    assert result["bounds_check"]["actual_safety_factor"] == pytest.approx(2.4)


def test_safety_factor_above_warn_below_passes():
    result = verify_calculation(
        "sigma",
        {"sigma": "50 MPa"},
        output_unit="MPa",
        bounds={
            "safety_factor": {
                "limit": "240 MPa",
                "min_required": 1.5,
                "warn_below": 3.0,
                "mode": "upper_limit",
            }
        },
    )
    assert result["status"] == "PASS"
    assert result["bounds_check"]["actual_safety_factor"] == pytest.approx(4.8)


def test_safety_factor_lower_limit_mode_passes():
    # lower_limit: the result is a capacity that must exceed the limit
    # (demand) by the required factor. SF = 300 / 100 = 3.0 >= 2.0.
    result = verify_calculation(
        "F_cap",
        {"F_cap": "300 N"},
        output_unit="N",
        bounds={
            "safety_factor": {
                "limit": "100 N",
                "min_required": 2.0,
                "mode": "lower_limit",
            }
        },
    )
    assert result["status"] == "PASS"
    assert result["bounds_check"]["actual_safety_factor"] == pytest.approx(3.0)


def test_safety_factor_lower_limit_mode_fails():
    # SF = 150 / 100 = 1.5 < 2.0 required.
    result = verify_calculation(
        "F_cap",
        {"F_cap": "150 N"},
        output_unit="N",
        bounds={
            "safety_factor": {
                "limit": "100 N",
                "min_required": 2.0,
                "mode": "lower_limit",
            }
        },
    )
    assert result["status"] == "FAIL"
    assert "SAFETY_FACTOR_FAIL" in codes(result)
    assert result["bounds_check"]["actual_safety_factor"] == pytest.approx(1.5)


# ---------------------------------------------------------------------------
# Claim checking
# ---------------------------------------------------------------------------


def test_claim_unit_mismatch_fails():
    result = verify_calculation(
        "sigma",
        {"sigma": "100 MPa"},
        output_unit="MPa",
        claimed_result="100 V",
    )
    assert result["status"] == "FAIL"
    assert "CLAIM_UNIT_MISMATCH" in codes(result)


def test_claim_within_tolerance_passes():
    result = verify_calculation(
        "P",
        {"P": "100 W"},
        output_unit="W",
        claimed_result="100.005 W",
        rel_tol=1e-3,
    )
    assert result["status"] == "PASS"
    assert "CLAIM_MISMATCH" not in codes(result)


def test_claim_outside_tolerance_fails():
    result = verify_calculation(
        "P",
        {"P": "100 W"},
        output_unit="W",
        claimed_result="101 W",
        rel_tol=1e-3,
    )
    assert result["status"] == "FAIL"
    assert "CLAIM_MISMATCH" in codes(result)
    assert value(result) == pytest.approx(100.0)


# ---------------------------------------------------------------------------
# Tolerance corners
# ---------------------------------------------------------------------------


def test_tolerance_corner_breaching_operating_max_warns():
    # Nominal 9.5 W is inside the 10 W max; the +10% corner (10.45 W)
    # breaches it, which is a WARN rather than a FAIL.
    result = verify_calculation(
        "P",
        {"P": "9.5 W +- 10%"},
        output_unit="W",
        bounds={"max": "10 W"},
    )
    assert result["status"] == "WARN"
    assert result["computed"]["worst_case_max"] == pytest.approx(10.45)


def test_many_uncertain_inputs_fall_back_with_info_diagnostic():
    # Nine uncertain inputs exceed the exact corner-enumeration budget;
    # the fallback (e.g. RSS / sampling) must be announced at INFO level.
    names = [f"x{i}" for i in range(1, 10)]
    result = verify_calculation(
        " + ".join(names),
        {name: "1 m +- 5%" for name in names},
        output_unit="m",
    )
    assert result["status"] in ("PASS", "WARN")
    assert value(result) == pytest.approx(9.0)
    info_texts = [
        " ".join(str(d.get(k, "")) for k in ("code", "message", "hint")).lower()
        for d in result["diagnostics"]
        if str(d.get("severity", "")).upper() == "INFO"
    ]
    assert any("fallback" in text or "tolerance" in text for text in info_texts), result[
        "diagnostics"
    ]
