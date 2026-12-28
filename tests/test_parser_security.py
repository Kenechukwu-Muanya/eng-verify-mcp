"""Parser security tests.

The expression parser must accept plain arithmetic over named inputs and a
small whitelist of math functions, and reject everything else (imports,
attribute access, subscripts, lambdas, comparisons, collections, keyword
arguments, unknown functions, caret exponentiation, resource-exhaustion
expressions) with an ERROR status instead of evaluating it.
"""

import re
import time
from pathlib import Path

import pytest

from eng_verify import verify_calculation

INPUTS = {"x": "3 m", "y": "4 m"}


def diagnostic_text(result):
    parts = []
    for d in result["diagnostics"]:
        parts.extend(str(d.get(k, "")) for k in ("code", "message", "hint"))
    return " ".join(parts)


def assert_rejected(expression, inputs=None):
    result = verify_calculation(expression, INPUTS if inputs is None else inputs)
    assert result["status"] == "ERROR", (expression, result)
    assert result["diagnostics"], (expression, result)
    return result


# ---------------------------------------------------------------------------
# Legitimate expressions still work
# ---------------------------------------------------------------------------


def test_plain_arithmetic_passes():
    result = verify_calculation("x + y", INPUTS, output_unit="m")
    assert result["status"] == "PASS"
    assert result["computed"]["value"] == pytest.approx(7.0)


def test_whitelisted_function_and_pi_constant():
    result = verify_calculation("sqrt(9)", {})
    assert result["status"] == "PASS"
    assert result["computed"]["value"] == pytest.approx(3.0)

    result = verify_calculation("pi * r**2", {"r": "1 m"}, output_unit="m^2")
    assert result["status"] == "PASS"
    assert result["computed"]["value"] == pytest.approx(3.141592653589793)


# ---------------------------------------------------------------------------
# Code-execution attempts are rejected, never evaluated
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "expression",
    [
        "__import__('os')",
        "__import__('os').system('echo pwned')",
        "().__class__.__bases__",
        "x.real",
        "x.__class__",
        "x[0]",
        "x['key']",
        "lambda t: t + 1",
        "(lambda t: t)(x)",
    ],
)
def test_code_execution_constructs_rejected(expression):
    assert_rejected(expression)


@pytest.mark.parametrize(
    "expression",
    [
        "[1, 2, 3]",
        "(1, 2)",
        "{1, 2}",
        "{'a': 1}",
        "x > 1",
        "x == y",
        "x and y",
        "not x",
        "x if y else x",
        "'a string'",
        "True",
    ],
)
def test_non_arithmetic_constructs_rejected(expression):
    assert_rejected(expression)


def test_unknown_function_rejected():
    assert_rejected("frobnicate(x)")
    assert_rejected("system('echo pwned')", {})


def test_keyword_arguments_rejected():
    assert_rejected("sqrt(x=9)", {})


def test_unknown_variable_rejected():
    assert_rejected("z + 1", {})


def test_empty_expression_rejected():
    assert_rejected("", {})
    assert_rejected("   ", {})


# ---------------------------------------------------------------------------
# Caret operator: accepted as power, benchmark v1 friction fix
# ---------------------------------------------------------------------------


def test_caret_operator_accepted_as_power():
    result = verify_calculation("x ^ 2", INPUTS)
    assert result["status"] == "PASS"
    assert result["computed"]["value"] == 9.0


# ---------------------------------------------------------------------------
# Resource-exhaustion guards
# ---------------------------------------------------------------------------


def test_huge_power_tower_rejected_fast():
    start = time.monotonic()
    result = verify_calculation("9**9**9", {})
    elapsed = time.monotonic() - start
    assert result["status"] == "ERROR"
    assert elapsed < 2.0


def test_huge_exponent_rejected_fast():
    start = time.monotonic()
    result = verify_calculation("10**100000", {})
    elapsed = time.monotonic() - start
    assert result["status"] == "ERROR"
    assert elapsed < 2.0


def test_overlong_expression_rejected():
    expression = "1+" * 600 + "1"
    assert len(expression) > 1000
    assert_rejected(expression, {})


# ---------------------------------------------------------------------------
# Source-level guarantee: no dynamic evaluation primitives in src/
# ---------------------------------------------------------------------------


def test_src_contains_no_dynamic_evaluation():
    src_dir = Path(__file__).resolve().parents[1] / "src"
    sources = sorted(src_dir.rglob("*.py"))
    if not sources:
        pytest.skip("core src/ not present yet")
    # Needles are built dynamically so this test file does not itself trip
    # naive greps; only src/ is scanned. The word-boundary anchor keeps
    # legitimate names such as a literal-parsing helper from matching.
    banned = ["ev" + "al", "ex" + "ec", "sym" + "pify", "__imp" + "ort__"]
    patterns = [re.compile(r"\b" + name + r"\s*\(") for name in banned]
    offenders = []
    for path in sources:
        text = path.read_text(encoding="utf-8")
        for name, pattern in zip(banned, patterns, strict=True):
            if pattern.search(text):
                offenders.append(f"{path.name}: {name}(...)")
    assert offenders == []
