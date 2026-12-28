import pytest

from eng_verify import verify_calculation


def codes(result):
    return {d["code"] for d in result["diagnostics"]}


def test_hydraulic_mixed_units_correct_claim_passes():
    result = verify_calculation(
        "p * pi * d**2 / 4",
        {"p": "1500 psi", "d": "2 inch"},
        output_unit="kN",
        claimed_result="20.962 kN",
    )
    assert result["computed"]["value"] == pytest.approx(20.962, rel=1e-3)
    assert "CLAIM_UNIT_MISMATCH" not in codes(result)
    assert result["status"] == "PASS"


def test_wire_drop_correct_claim_passes():
    result = verify_calculation(
        "I * rho * L / A",
        {"I": "10 A", "rho": "1.68e-8 ohm*m", "L": "10 m", "A": "1.5 mm^2"},
        output_unit="V",
        claimed_result="1.1200 V",
    )
    assert result["computed"]["value"] == pytest.approx(1.12, rel=1e-3)
    assert "CLAIM_UNIT_MISMATCH" not in codes(result)
    assert result["status"] == "PASS"
