"""The twelve canonical domain cases.

Each case is a realistic engineering calculation (several with a planted
LLM-style error: a 1000x unit slip, a dropped 2*pi, a missing square, an
offset temperature raised to the fourth power). Expected values were
recomputed independently; assertions use approx comparisons.
"""

import pytest

from eng_verify import check_equation, verify_calculation


def codes(result):
    return {d["code"] for d in result["diagnostics"]}


def value(result):
    assert result["computed"] is not None, result
    return result["computed"]["value"]


def first_numeric(result):
    """First numeric solution, tolerating dict or plain-float entries."""
    solutions = result["numeric_solutions"]
    assert solutions, result
    first = solutions[0]
    if isinstance(first, dict):
        return first["value"]
    return float(first)


# 1. Cantilever bending stress: claimed 0.1 MPa, actually 100 MPa.
def test_case01_cantilever_claim_mismatch():
    result = verify_calculation(
        "F * L * c / I",
        {
            "F": "500 N",
            "L": "600 mm",
            "c": "15 mm",
            "I": "45000 mm^4",
        },
        output_unit="MPa",
        claimed_result="0.1 MPa",
    )
    assert result["status"] == "FAIL"
    assert "CLAIM_MISMATCH" in codes(result)
    assert value(result) == pytest.approx(100.0)
    assert result["claim_check"]
    assert result["claim_check"]["rel_error"] > 0.9


# 2. Double-shear pin: stress inside yield but safety factor too low.
def test_case02_pin_shear_safety_factor_fail():
    result = verify_calculation(
        "F / (n * pi * d**2 / 4)",
        {
            "F": "18 kN",
            "n": {"value": 2, "unit": "dimensionless"},
            "d": "8 mm",
        },
        output_unit="MPa",
        bounds={
            "safety_factor": {
                "limit": "240 MPa",
                "min_required": 1.5,
                "mode": "upper_limit",
            }
        },
    )
    assert result["status"] == "FAIL"
    assert "SAFETY_FACTOR_FAIL" in codes(result)
    assert value(result) == pytest.approx(179.05, rel=1e-3)
    assert result["bounds_check"]["actual_safety_factor"] == pytest.approx(1.34, rel=1e-2)


# 3. Shaft torque from power/speed: claimed 10 N*m, actually ~95.5 N*m
#    (the classic rpm vs rad/s slip).
def test_case03_shaft_torque_claim_mismatch():
    result = verify_calculation(
        "P / omega",
        {"P": "15 kW", "omega": "1500 rpm"},
        output_unit="N*m",
        claimed_result="10 N*m",
    )
    assert result["status"] == "FAIL"
    assert "CLAIM_MISMATCH" in codes(result)
    assert value(result) == pytest.approx(95.49, rel=1e-3)


# 4. Kinematics typo: 0.5*a*t instead of 0.5*a*t**2 is dimensionally wrong.
def test_case04_kinematics_typo_is_dimensional_error():
    result = verify_calculation(
        "v0 * t + 0.5 * a * t",
        {"v0": "10 m/s", "t": "2 s", "a": "3 m/s^2"},
    )
    assert result["status"] == "ERROR"
    assert "DIMENSIONAL_MISMATCH" in codes(result)
    assert result.get("computed") is None
    assert result["dimensional_check"]


# 5. Voltage divider: nominal inside spec, tolerance corner breaches the
#    operating max (but not abs_max), so WARN.
def test_case05_voltage_divider_tolerance_corner_warns():
    result = verify_calculation(
        "Vin * R2 / (R1 + R2)",
        {
            "Vin": "12 V",
            "R1": "10 kOhm +- 5%",
            "R2": "3.3 kOhm +- 5%",
        },
        output_unit="V",
        bounds={"max": "3.15 V", "abs_max": "3.6 V"},
    )
    assert result["status"] == "WARN"
    assert value(result) == pytest.approx(2.977, rel=1e-3)
    assert result["computed"]["worst_case_min"] == pytest.approx(2.759, rel=1e-3)
    assert result["computed"]["worst_case_max"] == pytest.approx(3.207, rel=1e-3)
    severities = {str(d["severity"]).upper() for d in result["diagnostics"]}
    assert "WARN" in severities


# 6. Resistor dissipation inside rating but beyond the derated limit.
def test_case06_resistor_derating_warns():
    result = verify_calculation(
        "I**2 * R",
        {"I": "0.45 A", "R": "1 ohm"},
        output_unit="W",
        bounds={"max": "0.25 W", "derating_factor": 0.75},
    )
    assert result["status"] == "WARN"
    assert "DERATING_EXCEEDED" in codes(result)
    assert value(result) == pytest.approx(0.2025)


# 7. RC cutoff: claimed value is 2*pi too high (forgot the 2*pi).
def test_case07_rc_cutoff_claim_mismatch():
    result = verify_calculation(
        "1 / (2 * pi * R * C)",
        {"R": "4.7 kOhm", "C": "100 nF"},
        output_unit="Hz",
        claimed_result="2127.66 Hz",
    )
    assert result["status"] == "FAIL"
    assert "CLAIM_MISMATCH" in codes(result)
    assert value(result) == pytest.approx(338.63, rel=1e-3)


# 8. Solve the voltage-drop equation for conductor cross-section.
def test_case08_solve_for_conductor_area():
    result = check_equation(
        "V_drop = 2 * I * rho * L / A",
        {
            "I": "10 A",
            "rho": "1.68e-8 ohm*m",
            "L": "15 m",
            "V_drop": "0.5 V",
        },
        solve_for="A",
        output_unit="mm^2",
    )
    assert result["status"] == "PASS"
    assert result["dimensionally_consistent"] is True
    assert result["lhs_dimensionality"]
    assert result["rhs_dimensionality"]
    assert result["symbolic_solutions"]
    assert all(isinstance(s, str) for s in result["symbolic_solutions"])
    assert first_numeric(result) == pytest.approx(10.08, rel=1e-3)


# 9. MOSFET junction temperature beyond absolute maximum.
def test_case09_mosfet_junction_abs_max_exceeded():
    result = verify_calculation(
        "T_amb + P * (Rjc + Rcs + Rsa)",
        {
            "T_amb": "45 degC",
            "P": "18 W",
            "Rjc": "1.2 K/W",
            "Rcs": "0.5 K/W",
            "Rsa": "4.5 K/W",
        },
        output_unit="degC",
        bounds={"max": "125 degC", "abs_max": "150 degC"},
    )
    assert result["status"] == "FAIL"
    assert "ABS_MAX_EXCEEDED" in codes(result)
    assert value(result) == pytest.approx(156.6)


# 10. Stefan-Boltzmann: degC in a T**4 term is an error; kelvin passes.
#     5.67e-8 * 0.9 * 0.5 * 298.15**4 = 201.62 W (recomputed).
def test_case10_radiative_offset_unit_error_and_kelvin_pass():
    inputs = {
        "sigma": "5.67e-8 W/(m^2*K^4)",
        "eps": {"value": 0.9, "unit": "dimensionless"},
        "A": "0.5 m^2",
        "T": "25 degC",
    }
    result = verify_calculation("sigma * eps * A * T**4", inputs, output_unit="W")
    assert result["status"] == "ERROR"
    assert "OFFSET_UNIT_IN_NONLINEAR_OP" in codes(result)

    inputs["T"] = "298.15 K"
    result = verify_calculation("sigma * eps * A * T**4", inputs, output_unit="W")
    assert result["status"] == "PASS"
    assert value(result) == pytest.approx(201.62, rel=1e-3)


# 11. Conduction through insulation: degC difference is a valid delta.
def test_case11_conduction_heat_flow_passes():
    result = verify_calculation(
        "k * A * (T_hot - T_cold) / L",
        {
            "k": "0.04 W/(m*K)",
            "A": "2500 cm^2",
            "T_hot": "80 degC",
            "T_cold": "20 degC",
            "L": "50 mm",
        },
        output_unit="W",
    )
    assert result["status"] == "PASS"
    assert value(result) == pytest.approx(12.0)


# 12. Coolant heat removal with volumetric flow and delta temperature.
def test_case12_coolant_heat_removal_passes():
    result = verify_calculation(
        "rho * Vdot * cp * dT",
        {
            "rho": "997 kg/m^3",
            "Vdot": "6 L/min",
            "cp": "4.186 kJ/(kg*K)",
            "dT": "12 delta_degC",
        },
        output_unit="kW",
    )
    assert result["status"] == "PASS"
    assert value(result) == pytest.approx(5.008, rel=1e-3)
