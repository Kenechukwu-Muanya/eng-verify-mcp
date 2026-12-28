"""eng-verify: deterministic engineering and physics verification.

Public API:
    verify_calculation(expression, inputs, ...) -> dict
    check_equation(equation, variables, ...) -> dict
    convert_quantity(value, from_unit, to_unit) -> dict
"""

from .engine import check_equation, convert_quantity, verify_calculation

__version__ = "0.1.2"

__all__ = [
    "__version__",
    "check_equation",
    "convert_quantity",
    "verify_calculation",
]
