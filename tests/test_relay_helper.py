import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "benchmark" / "relay.py"


def run(payload):
    return subprocess.run(
        [sys.executable, str(HELPER)],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        cwd=ROOT,
        check=False,
    )


def test_relay_preserves_claim_exactly():
    result = run(
        {
            "tool": "verify_calculation",
            "arguments": {
                "expression": "k * A * dT / L",
                "inputs": {
                    "k": {"value": 200, "unit": "W/(m*K)"},
                    "A": {"value": 100, "unit": "cm**2"},
                    "dT": {"value": 50, "unit": "K"},
                    "L": {"value": 100, "unit": "mm"},
                },
                "output_unit": "W",
                "claimed_result": {"value": 100, "unit": "W"},
            },
        }
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["computed"]["value"] == 1000.0
    assert payload["claim_check"]["claimed_value"] == 100
    assert payload["claim_check"]["matches"] is False
    assert payload["status"] == "FAIL"


def test_relay_rejects_unknown_tool_loudly():
    result = run({"tool": "nope", "arguments": {}})
    assert result.returncode != 0
    assert "unknown tool" in result.stderr.lower()


def test_relay_check_equation_and_convert():
    eq = run(
        {
            "tool": "check_equation",
            "arguments": {
                "equation": "V = I * R",
                "variables": {"V": "12 V", "I": "2 A", "R": "6 ohm"},
            },
        }
    )
    assert eq.returncode == 0, eq.stderr
    assert json.loads(eq.stdout)["status"] == "PASS"

    conv = run(
        {
            "tool": "convert_quantity",
            "arguments": {"value": 1500, "from_unit": "rpm", "to_unit": "rad/s"},
        }
    )
    assert conv.returncode == 0, conv.stderr
    assert abs(json.loads(conv.stdout)["value"] - 157.07963267948966) < 1e-9
