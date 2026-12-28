import pytest

from eng_verify import check_equation, convert_quantity, verify_calculation


def codes(result):
    return [d["code"] for d in result["diagnostics"]]


@pytest.mark.parametrize(
    "equation", ["y = ((-1)**0.5)**2", "y = (1/0)**2"]
)
def test_complex_or_infinite_symbolic_base_is_clean_error(equation):
    result = check_equation(equation, {}, solve_for="y")
    assert result["status"] == "ERROR", result


def test_kelvin_plus_kelvin_film_temperature():
    result = verify_calculation(
        "(T_s + T_inf) / 2",
        {"T_s": "400 K", "T_inf": "300 K"},
        output_unit="K",
    )
    assert result["status"] == "PASS", result
    assert result["computed"]["value"] == pytest.approx(350.0)


def test_kelvin_plus_kelvin_check_equation():
    result = check_equation(
        "T_film = (T_s + T_inf) / 2",
        {"T_s": "400 K", "T_inf": "300 K"},
        solve_for="T_film",
        output_unit="K",
    )
    assert result["status"] == "PASS", result
    assert result["numeric_solutions"][0]["value"] == pytest.approx(350.0)


def test_linearised_radiation_kelvin_sum():
    result = verify_calculation(
        "(T_s + T_surr) * (T_s**2 + T_surr**2)",
        {"T_s": "400 K", "T_surr": "300 K"},
        output_unit="K**3",
    )
    assert result["status"] == "PASS", result
    assert result["computed"]["value"] == pytest.approx(175_000_000.0)


@pytest.mark.parametrize(
    "expression,inputs",
    [
        ("T1 + T2", {"T1": "25 degC", "T2": "30 degC"}),
        ("T1 + T2", {"T1": "25 degC", "T2": "300 K"}),
        ("T1 + T2", {"T1": "300 K", "T2": "25 degC"}),
        (
            "T_amb + (T1 + T2)",
            {"T_amb": "25 degC", "T1": "300 K", "T2": "300 K"},
        ),
    ],
)
def test_offset_plus_absolute_still_rejected(expression, inputs):
    result = verify_calculation(expression, inputs, output_unit="degC")
    assert result["status"] == "ERROR", result
    assert "OFFSET_UNIT_ADDITION_ERROR" in codes(result)


def test_unary_plus_preserves_temperature_delta():
    result = verify_calculation(
        "T_amb + +(P * R_th)",
        {"T_amb": "45 degC", "P": "10 W", "R_th": "2 K/W"},
        output_unit="degC",
    )
    assert result["status"] == "PASS", result
    assert result["computed"]["value"] == pytest.approx(65.0)


def test_convert_quantity_rejects_bool():
    result = convert_quantity(True, "m", "km")
    assert result["status"] == "ERROR", result


def test_solved_delta_inside_sum_rejects_degc_output():
    result = check_equation(
        "T_j = T_amb + dT",
        {"T_j": "125 degC", "T_amb": "45 degC"},
        solve_for="dT",
        output_unit="degC",
    )
    assert result["status"] == "ERROR", result
    assert "OUTPUT_UNIT_MISMATCH" in codes(result)


def test_solved_delta_inside_sum_accepts_delta_output():
    result = check_equation(
        "T_j = T_amb + dT",
        {"T_j": "125 degC", "T_amb": "45 degC"},
        solve_for="dT",
        output_unit="delta_degC",
    )
    assert result["status"] == "PASS", result
    assert result["numeric_solutions"][0]["value"] == pytest.approx(80.0)


def test_rewritten_fourier_solves_cold_temperature():
    result = check_equation(
        "Q = k * A * (-T_cold + T_hot) / L",
        {
            "Q": "12 W",
            "k": "0.04 W/(m*K)",
            "A": "0.25 m**2",
            "T_hot": "80 degC",
            "L": "50 mm",
        },
        solve_for="T_cold",
        output_unit="degC",
    )
    assert result["status"] == "PASS", result
    assert result["numeric_solutions"][0]["value"] == pytest.approx(20.0)
