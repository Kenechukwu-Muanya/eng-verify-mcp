"""Unit handling and dimensional-analysis tests.

Covers offset (affine) temperature units, dimensionless enforcement for
transcendental functions, angle handling, rotational speed, percent/ppm,
rejection of ambiguous gauge pressure, unit conversion (including the
degC -> K offset), and unicode unit symbols.
"""

import math

import pytest

from eng_verify import convert_quantity, verify_calculation


def codes(result):
    return {d["code"] for d in result["diagnostics"]}


def value(result):
    assert result["computed"] is not None, result
    return result["computed"]["value"]


# ---------------------------------------------------------------------------
# Offset temperature units
# ---------------------------------------------------------------------------


def test_degc_minus_degc_is_a_delta():
    result = verify_calculation(
        "T_hot - T_cold",
        {"T_hot": "80 degC", "T_cold": "20 degC"},
        output_unit="delta_degC",
    )
    assert result["status"] == "PASS"
    assert value(result) == pytest.approx(60.0)


def test_degc_plus_degc_is_an_error():
    result = verify_calculation("T1 + T2", {"T1": "80 degC", "T2": "20 degC"})
    assert result["status"] == "ERROR"
    assert "OFFSET_UNIT_ADDITION_ERROR" in codes(result)


def test_degc_plus_temperature_rise_is_allowed():
    # T_amb + P * R_th: degC + W * (K/W) is the classic junction-temp sum.
    result = verify_calculation(
        "T_amb + P * R_th",
        {"T_amb": "45 degC", "P": "10 W", "R_th": "2 K/W"},
        output_unit="degC",
    )
    assert result["status"] == "PASS"
    assert value(result) == pytest.approx(65.0)


# ---------------------------------------------------------------------------
# Transcendental functions require dimensionless arguments
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("expression", ["exp(x)", "log(x)", "ln(x)"])
def test_exp_log_reject_dimensioned_argument(expression):
    result = verify_calculation(expression, {"x": "2 m"})
    assert result["status"] == "ERROR"
    assert result["diagnostics"]


def test_exp_of_dimensionless_passes():
    result = verify_calculation("exp(x)", {"x": {"value": 1, "unit": "dimensionless"}})
    assert result["status"] == "PASS"
    assert value(result) == pytest.approx(math.e)


# ---------------------------------------------------------------------------
# Angles
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("expression", "theta", "expected"),
    [
        ("sin(theta)", "90 deg", 1.0),
        ("cos(theta)", "0 deg", 1.0),
        ("sin(theta)", "30 deg", 0.5),
    ],
)
def test_trig_accepts_degree_input(expression, theta, expected):
    result = verify_calculation(expression, {"theta": theta})
    assert result["status"] == "PASS"
    assert value(result) == pytest.approx(expected, abs=1e-9)


def test_bare_angle_beyond_two_pi_warns():
    # sin(10) with no unit: 10 rad or 10 deg? Ambiguous, so warn.
    result = verify_calculation("sin(10)", {})
    assert result["status"] == "WARN"
    assert "AMBIGUOUS_ANGLE_UNIT" in codes(result)
    assert value(result) == pytest.approx(math.sin(10))


def test_bare_angle_within_two_pi_does_not_warn():
    result = verify_calculation("sin(1)", {})
    assert result["status"] == "PASS"
    assert "AMBIGUOUS_ANGLE_UNIT" not in codes(result)
    assert value(result) == pytest.approx(math.sin(1))


# ---------------------------------------------------------------------------
# Rotational speed, percent / ppm, gauge pressure
# ---------------------------------------------------------------------------


def test_rpm_torque_conversion():
    result = convert_quantity(1500, "rpm", "rad/s")
    assert result["status"] == "PASS"
    assert result["value"] == pytest.approx(1500 * 2 * math.pi / 60)


def test_rpm_torque_from_power():
    result = verify_calculation(
        "P / omega",
        {"P": "15 kW", "omega": "1500 rpm"},
        output_unit="N*m",
        claimed_result="95.49 N*m",
        rel_tol=1e-3,
    )
    assert result["status"] == "PASS"
    assert value(result) == pytest.approx(95.493, rel=1e-3)


def test_percent_input():
    result = verify_calculation(
        "eta * P",
        {"eta": "85 percent", "P": "100 W"},
        output_unit="W",
    )
    assert result["status"] == "PASS"
    assert value(result) == pytest.approx(85.0)


def test_percent_to_ppm_conversion():
    result = convert_quantity(1, "percent", "ppm")
    assert result["status"] == "PASS"
    assert result["value"] == pytest.approx(10000.0)


def test_psig_is_rejected():
    # Gauge vs absolute pressure is ambiguous; psig must not silently parse.
    result = verify_calculation("P", {"P": "100 psig"})
    assert result["status"] == "ERROR"

    result = convert_quantity(100, "psig", "Pa")
    assert result["status"] == "ERROR"


# ---------------------------------------------------------------------------
# convert_quantity
# ---------------------------------------------------------------------------


def test_convert_degc_to_kelvin_reports_offset():
    result = convert_quantity(100, "degC", "K")
    assert result["status"] == "PASS"
    assert result["value"] == pytest.approx(373.15)
    assert result["unit"]
    note = str(result.get("factor_or_offset_note") or "")
    assert note
    assert "offset" in note.lower() or "273" in note
    assert isinstance(result["diagnostics"], list)


def test_convert_incompatible_units_is_error():
    result = convert_quantity(1, "m", "s")
    assert result["status"] == "ERROR"
    assert result.get("value") is None
    assert result["diagnostics"]


def test_convert_plain_factor():
    result = convert_quantity(2.5, "kW", "W")
    assert result["status"] == "PASS"
    assert result["value"] == pytest.approx(2500.0)


# ---------------------------------------------------------------------------
# Unicode unit symbols
# ---------------------------------------------------------------------------


def test_unicode_degree_celsius():
    result = verify_calculation("T", {"T": "45 °C"}, output_unit="degC")
    assert result["status"] == "PASS"
    assert value(result) == pytest.approx(45.0)


def test_unicode_omega():
    result = verify_calculation(
        "V / R",
        {"V": "10 V", "R": "10 kΩ"},
        output_unit="mA",
    )
    assert result["status"] == "PASS"
    assert value(result) == pytest.approx(1.0)


def test_unicode_micro():
    result = verify_calculation("L", {"L": "500 µm"}, output_unit="mm")
    assert result["status"] == "PASS"
    assert value(result) == pytest.approx(0.5)
