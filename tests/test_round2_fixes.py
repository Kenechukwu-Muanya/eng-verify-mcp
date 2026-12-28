import json
import math
import multiprocessing
import threading
import time

import pytest

from eng_verify import check_equation, convert_quantity, symbolic, verify_calculation


def codes(result):
    return [d["code"] for d in result["diagnostics"]]


@pytest.mark.parametrize(
    "equation",
    ["y = sqrt()", "y = atan2(1)", "y = min()", "y = sin(1, 2)"],
)
def test_check_equation_wrong_arity_is_clean_error(equation):
    result = check_equation(equation, {}, solve_for="y")
    assert result["status"] == "ERROR", result
    assert "INVALID_ARGUMENTS" in codes(result)


@pytest.mark.parametrize(
    "equation,variables",
    [
        ("y = 2**(10**400)", {}),
        ("y = ((2**1000)**1000)**1000", {}),
        ("y = x**((2**1000)**1000)", {"x": "2 m"}),
    ],
)
def test_nested_power_towers_rejected_fast(equation, variables):
    start = time.monotonic()
    result = check_equation(equation, variables, solve_for="y")
    assert time.monotonic() - start < 1.0
    assert result["status"] == "ERROR", result
    assert "EXPONENT_TOO_LARGE" in codes(result)


def test_dimensionless_base_unknown_exponent_solves():
    result = check_equation("y = 2**x", {"y": "8"}, solve_for="x")
    assert result["status"] == "PASS", result
    assert result["numeric_solutions"][0]["value"] == pytest.approx(3.0)


def test_absolute_kelvin_plus_delta_stays_absolute():
    result = verify_calculation(
        "T_amb + (T_k + dT)",
        {"T_amb": "25 degC", "T_k": "300 K", "dT": "10 delta_degC"},
        output_unit="degC",
    )
    assert result["status"] == "ERROR", result
    assert "OFFSET_UNIT_ADDITION_ERROR" in codes(result)


def test_kelvin_minus_kelvin_is_delta():
    result = verify_calculation(
        "T_amb + (T_hot - T_cold)",
        {"T_amb": "25 degC", "T_hot": "350 K", "T_cold": "300 K"},
        output_unit="degC",
    )
    assert result["status"] == "PASS", result
    assert result["computed"]["value"] == pytest.approx(75.0)


def test_delta_plus_delta_is_delta():
    result = verify_calculation(
        "T_amb + dT1 + dT2",
        {"T_amb": "25 degC", "dT1": "10 delta_degC", "dT2": "5 delta_degC"},
        output_unit="degC",
    )
    assert result["status"] == "PASS", result
    assert result["computed"]["value"] == pytest.approx(40.0)


@pytest.mark.parametrize("expression", ["T_amb + 1 * T_k", "T_amb + T_k / 2"])
def test_scaled_absolute_kelvin_stays_absolute(expression):
    result = verify_calculation(
        expression,
        {"T_amb": "25 degC", "T_k": "300 K"},
        output_unit="degC",
    )
    assert result["status"] == "ERROR", result
    assert "OFFSET_UNIT_ADDITION_ERROR" in codes(result)


def test_derived_kelvin_rise_still_delta():
    result = verify_calculation(
        "T_amb + P * R_th",
        {"T_amb": "45 degC", "P": "18 W", "R_th": "6.2 K/W"},
        output_unit="degC",
    )
    assert result["status"] == "PASS", result
    assert result["computed"]["value"] == pytest.approx(156.6)


FOURIER = "Q = k * A * (T_hot - T_cold) / L"
FOURIER_VARS = {"k": "0.04 W/(m*K)", "A": "0.25 m**2", "L": "50 mm", "Q": "12 W"}


def test_fourier_solve_cold_side_degc():
    result = check_equation(
        FOURIER,
        {**FOURIER_VARS, "T_hot": "80 degC"},
        solve_for="T_cold",
        output_unit="degC",
    )
    assert result["status"] == "PASS", result
    assert result["numeric_solutions"][0]["value"] == pytest.approx(20.0)


def test_fourier_solve_hot_side_degc():
    result = check_equation(
        FOURIER,
        {**FOURIER_VARS, "T_cold": "20 degC"},
        solve_for="T_hot",
        output_unit="degC",
    )
    assert result["status"] == "PASS", result
    assert result["numeric_solutions"][0]["value"] == pytest.approx(80.0)


def test_check_equation_offset_plus_bare_kelvin_rejected():
    result = check_equation(
        "T = T1 + T2",
        {"T1": "25 degC", "T2": "300 K"},
        solve_for="T",
        output_unit="degC",
    )
    assert result["status"] == "ERROR", result
    assert "OFFSET_UNIT_ADDITION_ERROR" in codes(result)


@pytest.mark.parametrize(
    "equation,variables",
    [
        ("dT = T_hot - T_cold", {"T_hot": "80 degC", "T_cold": "300 K"}),
        ("dT = T_hot - T_cold", {"T_hot": "350 K", "T_cold": "20 degC"}),
    ],
)
def test_check_equation_offset_kelvin_difference_is_delta(equation, variables):
    result = check_equation(
        equation, variables, solve_for="dT", output_unit="delta_degC"
    )
    assert result["status"] == "PASS", result
    expected = 80 - (300 - 273.15) if "300 K" in str(variables) else (350 - 273.15) - 20
    assert result["numeric_solutions"][0]["value"] == pytest.approx(expected)


def test_solved_delta_rejects_degc_output():
    result = check_equation(
        "dT = T_hot - T_cold",
        {"T_hot": "80 degC", "T_cold": "20 degC"},
        solve_for="dT",
        output_unit="degC",
    )
    assert result["status"] == "ERROR", result
    assert "OUTPUT_UNIT_MISMATCH" in codes(result)


def test_solved_delta_accepts_delta_output():
    result = check_equation(
        "dT = T_hot - T_cold",
        {"T_hot": "80 degC", "T_cold": "20 degC"},
        solve_for="dT",
        output_unit="delta_degC",
    )
    assert result["status"] == "PASS", result
    assert result["numeric_solutions"][0]["value"] == pytest.approx(60.0)


def test_spelled_percent_tolerance_is_relative():
    result = verify_calculation(
        "R", {"R": "10 kohm +- 5 percent"}, output_unit="kohm"
    )
    assert result["status"] == "PASS", result
    assert result["computed"]["worst_case_min"] == pytest.approx(9.5)
    assert result["computed"]["worst_case_max"] == pytest.approx(10.5)


def test_radian_tolerance_on_length_rejected():
    result = verify_calculation("L", {"L": "10 m +- 5 rad"}, output_unit="m")
    assert result["status"] == "ERROR", result
    assert "TOLERANCE_UNIT_MISMATCH" in codes(result)


def test_percent_tolerance_on_ppm_converts_units():
    result = verify_calculation(
        "x", {"x": "500 ppm +- 10 percent"}, output_unit="ppm"
    )
    assert result["status"] == "PASS", result
    assert result["computed"]["worst_case_max"] == pytest.approx(100500.0)


def test_infinite_rel_tol_rejected():
    result = verify_calculation(
        "x",
        {"x": "1 m"},
        output_unit="m",
        claimed_result="999 m",
        rel_tol=math.inf,
    )
    assert result["status"] == "ERROR", result
    assert "INVALID_REQUEST" in codes(result)
    json.dumps(result, allow_nan=False)


def test_convert_infinite_value_json_safe():
    result = convert_quantity(math.inf, "m", "km")
    assert result["status"] == "ERROR", result
    assert result["from_value"] is None
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize("unit,limit", [("degC", "150 degC"), ("degF", "300 degF")])
def test_safety_factor_on_offset_temperature_rejected(unit, limit):
    result = verify_calculation(
        "T",
        {"T": f"100 {unit}"},
        output_unit=unit,
        bounds={"safety_factor": {"limit": limit, "min_required": 1.2}},
    )
    assert result["status"] == "ERROR", result
    assert "SAFETY_FACTOR_INVALID" in codes(result)


def test_worker_thread_slow_solve_times_out_cleanly(monkeypatch):
    monkeypatch.setattr(symbolic, "SOLVE_TIMEOUT_SECONDS", 1.0)
    outcome = {}

    def run():
        outcome["result"] = check_equation(
            # Genuinely slow solve; the old equation failed fast instead.
            "exp(x) + x**7 = 0", {}, solve_for="x"
        )

    start = time.monotonic()
    thread = threading.Thread(target=run)
    thread.start()
    thread.join(timeout=10)
    assert not thread.is_alive()
    assert time.monotonic() - start < 10
    result = outcome["result"]
    assert result["status"] == "ERROR", result
    assert "SYMBOLIC_TIMEOUT" in codes(result)
    assert multiprocessing.active_children() == []
