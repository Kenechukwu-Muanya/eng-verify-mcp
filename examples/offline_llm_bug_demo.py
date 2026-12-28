"""Offline demo: catch a 1000x LLM unit slip, then verify the correction.

An LLM asked for the bending stress in a cantilever (F=500 N, L=600 mm,
c=15 mm, I=45000 mm^4) might confidently answer "0.1 MPa" after fumbling
the mm -> m conversions. The true stress is 100 MPa. This script runs the
claim through eng_verify (no network, no API keys), shows the FAIL with
its diagnostics, then re-checks the corrected claim and shows the PASS.

Run from the project root, either installed or straight from a checkout:

    python examples/offline_llm_bug_demo.py
"""

import sys
from pathlib import Path

try:
    from eng_verify import verify_calculation
except ImportError:  # running from a bare checkout without installing
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from eng_verify import verify_calculation

EXPRESSION = "F * L * c / I"
INPUTS = {
    "F": "500 N",
    "L": "600 mm",
    "c": "15 mm",
    "I": "45000 mm^4",
}


def show(label, result):
    computed = result.get("computed") or {}
    print(f"{label}: status={result['status']}")
    if computed:
        print(f"  computed = {computed['value']:.6g} {computed['unit']}")
    for diagnostic in result["diagnostics"]:
        print(f"  [{diagnostic['severity']}] {diagnostic['code']}: {diagnostic['message']}")
        if diagnostic.get("hint"):
            print(f"      hint: {diagnostic['hint']}")
    print()


def main():
    print("Cantilever bending stress, sigma = F*L*c/I")
    print(f"  inputs: {INPUTS}\n")

    wrong = verify_calculation(
        EXPRESSION,
        INPUTS,
        output_unit="MPa",
        claimed_result="0.1 MPa",
    )
    show("LLM claim '0.1 MPa'", wrong)

    corrected = verify_calculation(
        EXPRESSION,
        INPUTS,
        output_unit="MPa",
        claimed_result="100 MPa",
    )
    show("Corrected claim '100 MPa'", corrected)

    ok = wrong["status"] == "FAIL" and corrected["status"] == "PASS"
    print(
        "Demo OK: the 1000x slip was caught and the correction verified."
        if ok
        else "Demo FAILED: unexpected statuses above."
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
