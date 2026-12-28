import json
import time

import pytest

from eng_verify import check_equation, convert_quantity, verify_calculation
from eng_verify.schemas import QuantityObject


def codes(result):
    return {d["code"] for d in result["diagnostics"]}


def numeric(result):
    assert result["numeric_solutions"], result
    return result["numeric_solutions"][0]


# 1. Dimensional inference
def test_solve_unknown_in_addition():
    result = check_equation(
        "R_tot = R1 + R2", {"R_tot": "10 kohm", "R1": "3.3 kohm"},
        solve_for="R2", output_unit="kohm",
    )
    assert result["status"] == "PASS", result
    assert numeric(result)["value"] == pytest.approx(6.7)


def test_solve_thermal_resistance_in_addition():
    result = check_equation(
        "T_j = T_amb + P * R_th",
        {"T_j": "125 degC", "T_amb": "45 degC", "P": "18 W"},
        solve_for="R_th", output_unit="K/W",
    )
    assert result["status"] == "PASS", result
    assert numeric(result)["value"] == pytest.approx(80 / 18)


def test_solve_voltage_divider_resistor():
    result = check_equation(
        "Vout = Vin * R2 / (R1 + R2)",
        {"Vout": "3 V", "Vin": "12 V", "R2": "3.3 kohm"},
        solve_for="R1", output_unit="kohm",
    )
    assert result["status"] == "PASS", result
    assert numeric(result)["value"] == pytest.approx(9.9)


@pytest.mark.parametrize(
    "equation,variables,expected",
    [
        ("y = exp(x)", {"y": "10"}, 2.302585092994046),
        ("y = log(x)", {"y": "2"}, 7.38905609893065),
        ("y = asin(x)", {"y": "0.5"}, 0.479425538604203),
        ("y = sinh(x)", {"y": "1"}, 0.881373587019543),
    ],
)
def test_solve_transcendental_unknown(equation, variables, expected):
    result = check_equation(equation, variables, solve_for="x")
    assert result["status"] == "PASS", result
    assert numeric(result)["value"] == pytest.approx(expected, rel=1e-6)


@pytest.mark.parametrize("exponent", ["+2", "1+1", "n"])
def test_constant_exponent_forms(exponent):
    variables = {"x": "3 m"}
    if exponent == "n":
        variables["n"] = "2"
    result = check_equation(
        f"y = x**({exponent})", {**variables, "y": "9 m**2"}, solve_for="y",
        output_unit="m**2",
    )
    assert result["status"] == "PASS", result
    assert numeric(result)["value"] == pytest.approx(9.0)


def test_exponent_division_by_zero_is_clean_error():
    result = check_equation("y = x**(1/0)", {"x": "3 m"}, solve_for="y")
    assert result["status"] == "ERROR"
    assert codes(result)


def test_unconstrained_unknown_is_flagged():
    result = check_equation("V = V0 * R / R", {"V": "5 V", "V0": "5 V", "R": "10 ohm"},
                            solve_for="x")
    assert result["status"] == "ERROR", result
    assert "UNCONSTRAINED_UNKNOWN" in codes(result)


# 2. Symbolic safety
@pytest.mark.parametrize("equation,solve_for", [("y = 9**9**9", "y"), ("x**100000 = 1", "x")])
def test_symbolic_exponent_dos_rejected_fast(equation, solve_for):
    start = time.monotonic()
    result = check_equation(equation, {}, solve_for=solve_for)
    assert time.monotonic() - start < 1.0
    assert result["status"] == "ERROR"
    assert "EXPONENT_TOO_LARGE" in codes(result)


def test_solve_for_e_does_not_shadow_euler():
    result = check_equation(
        "sigma = E * e", {"sigma": "100 MPa", "E": "200 GPa"}, solve_for="e"
    )
    assert result["status"] == "PASS", result
    assert numeric(result)["value"] == pytest.approx(0.0005)


def test_symbolic_timeout_code_not_overwritten(monkeypatch):
    from eng_verify import symbolic

    def slow_solve(*args, **kwargs):
        raise symbolic.VerifyError("SYMBOLIC_TIMEOUT", "timed out")

    monkeypatch.setattr(symbolic.sp, "solve", slow_solve)
    if hasattr(symbolic.signal, "SIGALRM"):
        result = check_equation("y = x + 1", {"y": "2"}, solve_for="x")
        assert result["status"] == "ERROR"
        assert "SYMBOLIC_TIMEOUT" in codes(result)
    else:
        # No SIGALRM on Windows: solving runs in a spawned worker, so a
        # monkeypatch cannot cross into it. Drive the worker entry point
        # directly and assert the same invariant, that the timeout code
        # survives the worker boundary instead of being overwritten.
        from eng_verify.parser import parse_expression

        payloads = []

        class FakeQueue:
            def put(self, payload):
                payloads.append(payload)

        symbolic._solve_worker(
            parse_expression("y").body, parse_expression("x + 1").body,
            "x", {"y": 2.0}, FakeQueue(),
        )
        assert payloads[0] == ("ready",)
        assert payloads[1][0] == "error"
        assert payloads[1][1] == "SYMBOLIC_TIMEOUT"


# 3. check_equation offset and unit handling
def test_check_equation_offset_in_product_rejected():
    result = check_equation(
        "Q = k * A * dT / L",
        {"k": "0.04 W/(m*K)", "A": "0.25 m**2", "dT": "20 degC", "L": "0.05 m"},
        solve_for="Q", output_unit="W",
    )
    assert result["status"] == "ERROR"
    assert "OFFSET_UNIT_IN_NONLINEAR_OP" in codes(result)


def test_check_equation_offset_power_rejected():
    result = check_equation(
        "Q = sigma * A * T**4",
        {"sigma": "5.67e-8 W/(m**2*K**4)", "A": "1 m**2", "T": "25 degC"},
        solve_for="Q",
    )
    assert result["status"] == "ERROR"
    assert "OFFSET_UNIT_IN_NONLINEAR_OP" in codes(result)


def test_check_equation_offset_plus_offset_rejected():
    result = check_equation(
        "T = T1 + T2", {"T1": "20 degC", "T2": "30 degC"}, solve_for="T"
    )
    assert result["status"] == "ERROR"
    assert "OFFSET_UNIT_ADDITION_ERROR" in codes(result)


def test_solve_for_supplied_variable_keeps_its_unit():
    result = check_equation(
        "V = I * R", {"V": "12 V", "I": "3000 mA", "R": "4 ohm"}, solve_for="I"
    )
    assert result["status"] == "PASS", result
    assert numeric(result)["value"] == pytest.approx(3000.0)
    assert numeric(result)["unit"] == "mA"


def test_reference_expression_matches_any_root():
    result = check_equation(
        "x**2 = A", {"A": "9 m**2"}, solve_for="x", output_unit="m",
        reference_expression="sqrt(A)",
    )
    assert result["status"] == "PASS", result


# 4. Units and offset boundaries
@pytest.mark.parametrize("spec", ["45 degC +- 2 K", "45 degC +- 2 delta_degC"])
def test_offset_temperature_tolerance(spec):
    result = verify_calculation("T", {"T": spec}, output_unit="degC")
    assert result["status"] == "PASS", result
    assert result["computed"]["worst_case_min"] == pytest.approx(43.0)
    assert result["computed"]["worst_case_max"] == pytest.approx(47.0)


def test_degc_minus_degf_is_delta():
    result = verify_calculation(
        "T1 - T2", {"T1": "80 degC", "T2": "32 degF"}, output_unit="delta_degC"
    )
    assert result["status"] == "PASS", result
    assert result["computed"]["value"] == pytest.approx(80.0)


def test_absolute_kelvin_subtraction_is_not_delta_arithmetic():
    result = verify_calculation(
        "T1 - T2", {"T1": "25 degC", "T2": "300 K"}, output_unit="delta_degC"
    )
    assert result["status"] == "PASS", result
    assert result["computed"]["value"] == pytest.approx(-1.85)


def test_absolute_plus_computed_kelvin_rise_still_passes():
    result = verify_calculation(
        "T_amb + P * R_th",
        {"T_amb": "45 degC", "P": "18 W", "R_th": "6.2 K/W"},
        output_unit="degC",
    )
    assert result["status"] == "PASS", result
    assert result["computed"]["value"] == pytest.approx(156.6)


def test_unary_minus_offset_temperature_rejected():
    result = verify_calculation("-T", {"T": "45 degC"}, output_unit="degC")
    assert result["status"] == "ERROR"
    assert "OFFSET_UNIT_IN_NONLINEAR_OP" in codes(result)


def test_atan2_offset_temperature_rejected():
    result = verify_calculation(
        "atan2(T, T_ref)", {"T": "45 degC", "T_ref": "20 degC"}
    )
    assert result["status"] == "ERROR"
    assert "OFFSET_UNIT_IN_NONLINEAR_OP" in codes(result)


def test_convert_offset_to_delta_is_clean_error():
    result = convert_quantity(10, "degC", "delta_degC")
    assert result["status"] == "ERROR"
    assert result["from_value"] == 10
    assert result["from_unit"] == "degC"


def test_output_unit_offset_delta_mismatch_is_clean_error():
    result = verify_calculation("T", {"T": "45 degC"}, output_unit="delta_degC")
    assert result["status"] == "ERROR", result
    assert result["dimensional_check"]["consistent"] is False


def test_claimed_offset_against_delta_is_clean():
    result = verify_calculation(
        "dT", {"dT": "60 delta_degC"}, output_unit="delta_degC",
        claimed_result="60 degC",
    )
    assert result["status"] in {"FAIL", "ERROR"}, result
    json.dumps(result, allow_nan=False)


def test_bounds_offset_against_delta_is_clean():
    result = verify_calculation(
        "dT", {"dT": "60 delta_degC"}, output_unit="delta_degC",
        bounds={"max": "80 degC"},
    )
    assert result["status"] in {"FAIL", "ERROR"}, result
    json.dumps(result, allow_nan=False)


def test_min_offset_and_delta_is_clean_error():
    result = verify_calculation(
        "min(T, dT)", {"T": "45 degC", "dT": "10 delta_degC"}
    )
    assert result["status"] == "ERROR", result


@pytest.mark.parametrize(
    "spec", ["10 kohm +- -5%", {"value": 10, "unit": "kohm", "tol_pct": -5}]
)
def test_negative_tolerance_rejected(spec):
    result = verify_calculation("R", {"R": spec}, output_unit="kohm")
    assert result["status"] == "ERROR", result


def test_bad_percent_tolerance_is_clean_error():
    result = verify_calculation("R", {"R": "10 kohm +- abc%"}, output_unit="kohm")
    assert result["status"] == "ERROR"


def test_non_finite_quantity_string_rejected():
    result = verify_calculation("x", {"x": "1e400 m"}, output_unit="m")
    assert result["status"] == "ERROR"
    assert "NON_FINITE_VALUE" in codes(result)


def test_bool_claimed_result_rejected():
    result = verify_calculation("x", {"x": "1 m"}, output_unit="m", claimed_result=True)
    assert result["status"] == "ERROR"
    assert "INVALID_QUANTITY" in codes(result)


@pytest.mark.parametrize(
    "spec,expected_mohm",
    [("5 mOhm", 5.0), ("5000 uOhm", 5.0), ("0.000000000005 GOhm", 5.0)],
)
def test_ohm_prefix_spellings(spec, expected_mohm):
    result = verify_calculation("R", {"R": spec}, output_unit="milliohm")
    assert result["status"] == "PASS", result
    assert result["computed"]["value"] == pytest.approx(expected_mohm)


# 5. Parser guards
@pytest.mark.parametrize(
    "expression,inputs,expected",
    [
        ("sin(theta)", {"theta": "450 deg"}, 1.0),
        ("sin(theta)", {"theta": "10 rad"}, -0.54402111088937),
    ],
)
def test_explicit_angle_units_do_not_warn(expression, inputs, expected):
    result = verify_calculation(expression, inputs)
    assert result["status"] == "PASS", result
    assert "AMBIGUOUS_ANGLE_UNIT" not in codes(result)
    assert result["computed"]["value"] == pytest.approx(expected)


def test_bare_angle_beyond_two_pi_still_warns():
    result = verify_calculation("sin(theta)", {"theta": "10"})
    assert result["status"] == "WARN"
    assert "AMBIGUOUS_ANGLE_UNIT" in codes(result)


def test_complex_power_is_numeric_error():
    result = verify_calculation("(-2)**0.5", {})
    assert result["status"] == "ERROR"
    assert "NUMERIC_ERROR" in codes(result)


def test_huge_integer_constant_is_non_finite_error():
    result = verify_calculation("9" * 400, {})
    assert result["status"] == "ERROR"
    assert "NON_FINITE_VALUE" in codes(result)


@pytest.mark.parametrize("expression", ["sqrt()", "atan2(1)", "sin(1, 2)"])
def test_function_arity_checked(expression):
    result = verify_calculation(expression, {})
    assert result["status"] == "ERROR"
    assert "INVALID_ARGUMENTS" in codes(result)


@pytest.mark.parametrize("unit", ["1/0", "(m"])
def test_bad_unit_strings_are_clean_errors(unit):
    result = convert_quantity(1, unit, "m")
    assert result["status"] == "ERROR"


# 6. Engine payload semantics
def test_zero_nominal_claim_has_no_infinity():
    result = verify_calculation(
        "x - x", {"x": "1 m"}, output_unit="m", claimed_result="1 m"
    )
    assert result["status"] == "FAIL"
    assert result["claim_check"]["rel_error"] is None
    json.dumps(result, allow_nan=False)


def test_dimensional_check_false_on_offset_error():
    result = verify_calculation("T**2", {"T": "45 degC"})
    assert result["status"] == "ERROR"
    assert result["dimensional_check"]["consistent"] is False


def test_many_uncertain_inputs_sensitivity_is_two_sided():
    names = [f"x{i}" for i in range(1, 10)]
    inputs = {name: "1 m +- 50%" for name in names}
    inputs["x1"] = "1 m +- 50%"
    result = verify_calculation("1 / x1", inputs, output_unit="1/m")
    assert result["computed"]["worst_case_max"] > 1.9, result


def test_quantity_object_python_api():
    result = verify_calculation(
        "R", {"R": QuantityObject(value=10, unit="kohm", tol_pct=5)},
        output_unit="kohm",
    )
    assert result["status"] == "PASS", result
    assert result["computed"]["worst_case_max"] == pytest.approx(10.5)


def test_bare_numeric_claim_rejected_without_output_unit():
    result = verify_calculation("x", {"x": "100 MPa"}, claimed_result=100)
    assert result["status"] == "ERROR", result
    assert "INVALID_QUANTITY" in codes(result)


def test_bare_numeric_claim_uses_explicit_output_unit():
    result = verify_calculation(
        "x", {"x": "100 MPa"}, output_unit="MPa", claimed_result=100
    )
    assert result["status"] == "PASS", result


def test_validation_error_payload_has_consistent_keys():
    result = verify_calculation("x", {"x": "1 m"}, rel_tol=-1)
    assert result["status"] == "ERROR"
    assert {"computed", "dimensional_check", "bounds_check", "claim_check"} <= set(result)


# 7. Bounds
def test_safety_factor_corner_breach_fails():
    result = verify_calculation(
        "sigma", {"sigma": "150 MPa +- 20%"}, output_unit="MPa",
        bounds={"safety_factor": {"limit": "240 MPa", "min_required": 1.5}},
    )
    assert result["status"] == "FAIL", result
    assert "SAFETY_FACTOR_FAIL" in codes(result)
    assert result["bounds_check"]["actual_safety_factor"] == pytest.approx(1.6)
    assert result["bounds_check"]["worst_case_safety_factor"] == pytest.approx(240 / 180)


def test_safety_factor_zero_nominal_passes_with_info():
    result = verify_calculation(
        "sigma", {"sigma": "0 MPa"}, output_unit="MPa",
        bounds={"safety_factor": {"limit": "240 MPa", "min_required": 1.5}},
    )
    assert result["status"] == "PASS", result
    assert result["bounds_check"]["actual_safety_factor"] is None
    assert any(d["severity"] == "INFO" for d in result["diagnostics"])


@pytest.mark.parametrize(
    "sigma,limit", [("-50 MPa", "240 MPa"), ("50 MPa", "-240 MPa")]
)
def test_safety_factor_negative_values_diagnosed(sigma, limit):
    result = verify_calculation(
        "sigma", {"sigma": sigma}, output_unit="MPa",
        bounds={"safety_factor": {"limit": limit, "min_required": 1.5}},
    )
    assert result["status"] == "ERROR", result
    assert "SAFETY_FACTOR_INVALID" in codes(result)


def test_derating_offset_temperature_rejected():
    result = verify_calculation(
        "T", {"T": "100 degC"}, output_unit="degC",
        bounds={"max": "125 degC", "derating_factor": 0.8},
    )
    assert result["status"] == "ERROR", result
    assert "DERATING_OFFSET_UNIT" in codes(result)


def test_abs_margins_always_populated():
    result = verify_calculation(
        "T", {"T": "100 degC"}, output_unit="degC",
        bounds={"abs_min": "-40 degC", "abs_max": "150 degC"},
    )
    assert result["status"] == "PASS", result
    assert result["bounds_check"]["abs_max_margin"] == pytest.approx(50.0)
    assert result["bounds_check"]["abs_min_margin"] == pytest.approx(140.0)


def test_bare_tolerance_inherits_unit():
    result = verify_calculation("R", {"R": "10 kohm +- 0.5"}, output_unit="kohm")
    assert result["status"] == "PASS", result
    assert result["computed"]["worst_case_max"] == pytest.approx(10.5)


def test_solve_from_worker_thread_uses_spawned_worker():
    import threading

    outcome = {}

    def run():
        outcome["result"] = check_equation(
            "R_tot = R1 + R2", {"R_tot": "10 kohm", "R1": "3.3 kohm"},
            solve_for="R2", output_unit="kohm",
        )

    thread = threading.Thread(target=run)
    thread.start()
    thread.join(timeout=30)
    assert not thread.is_alive()
    assert outcome["result"]["status"] == "PASS", outcome
    assert outcome["result"]["numeric_solutions"][0]["value"] == pytest.approx(6.7)
