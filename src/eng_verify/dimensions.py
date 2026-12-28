"""Dimensional analysis helpers, including unknown-variable dimensions.

For check_equation with a solve_for variable that has no supplied value,
each side's dimension is tracked as a known dimension vector plus a
coefficient times the unknown's dimension. Equating both sides either
proves consistency or derives the dimension the unknown must carry.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from fractions import Fraction

from .errors import VerifyError
from .parser import CONSTANTS, check_power_magnitude
from .units import dimensionality_str


def dimension_vector(quantity) -> dict[str, Fraction]:
    return {
        str(name).strip("[]"): Fraction(str(exp))
        for name, exp in quantity.dimensionality.items()
        if exp != 0
    }


def vector_to_str(vector: dict[str, Fraction]) -> str:
    if not vector:
        return "dimensionless"
    parts = []
    for name in sorted(vector):
        exp = vector[name]
        if exp == 1:
            parts.append(f"[{name}]")
        elif exp.denominator == 1:
            parts.append(f"[{name}] ** {exp.numerator}")
        else:
            parts.append(f"[{name}] ** ({exp.numerator}/{exp.denominator})")
    return " * ".join(parts)


@dataclass
class DimExpr:
    vector: dict[str, Fraction] = field(default_factory=dict)
    unknown_coeff: Fraction = Fraction(0)

    def _combine(self, other: DimExpr, sign: int) -> DimExpr:
        vector = dict(self.vector)
        for name, exp in other.vector.items():
            vector[name] = vector.get(name, Fraction(0)) + sign * exp
            if vector[name] == 0:
                del vector[name]
        return DimExpr(vector, self.unknown_coeff + sign * other.unknown_coeff)

    def multiply(self, other: DimExpr) -> DimExpr:
        return self._combine(other, 1)

    def divide(self, other: DimExpr) -> DimExpr:
        return self._combine(other, -1)

    def power(self, exponent: Fraction) -> DimExpr:
        return DimExpr(
            {name: exp * exponent for name, exp in self.vector.items() if exp * exponent},
            self.unknown_coeff * exponent,
        )

    def require_same(
        self, other: DimExpr, context: str, constraints: list | None = None
    ) -> DimExpr:
        if self.unknown_coeff == other.unknown_coeff:
            if self.vector != other.vector:
                raise VerifyError(
                    "DIMENSIONAL_MISMATCH",
                    f"Incompatible dimensions in {context}: "
                    f"{vector_to_str(self.vector)} vs {vector_to_str(other.vector)}.",
                    "Both sides of + and - must carry identical dimensions.",
                )
            return self
        # vector_l + coeff_l * D = vector_r + coeff_r * D fixes D.
        coeff_diff = self.unknown_coeff - other.unknown_coeff
        inferred = {}
        for name in set(self.vector) | set(other.vector):
            diff = other.vector.get(name, Fraction(0)) - self.vector.get(
                name, Fraction(0)
            )
            value = diff / coeff_diff
            if value:
                inferred[name] = value
        if constraints is not None:
            constraints.append(inferred)
        resolved = dict(self.vector)
        for name, exp in inferred.items():
            resolved[name] = resolved.get(name, Fraction(0)) + self.unknown_coeff * exp
            if resolved[name] == 0:
                del resolved[name]
        return DimExpr(resolved, Fraction(0))


def _constant_exponent(node: ast.AST, variables: dict | None = None) -> Fraction:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return Fraction(str(node.value))
    if isinstance(node, ast.Name) and variables and node.id in variables:
        quantity = variables[node.id]
        if str(quantity.dimensionality) == "dimensionless":
            return Fraction(str(float(quantity.to_base_units().magnitude)))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = _constant_exponent(node.operand, variables)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
        left = _constant_exponent(node.left, variables)
        right = _constant_exponent(node.right, variables)
        check_power_magnitude(left, right)
        try:
            return left**right
        except (ZeroDivisionError, OverflowError, ValueError) as exc:
            raise VerifyError(
                "DIMENSIONAL_MISMATCH", "Exponent expression is not a finite constant."
            ) from exc
    if isinstance(node, ast.BinOp) and isinstance(
        node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)
    ):
        left = _constant_exponent(node.left, variables)
        right = _constant_exponent(node.right, variables)
        try:
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            return left / right
        except ZeroDivisionError as exc:
            raise VerifyError(
                "DIMENSIONAL_MISMATCH",
                "Exponent expression divides by zero.",
                "Give the exponent as a finite numeric constant.",
            ) from exc
    raise VerifyError(
        "DIMENSIONAL_MISMATCH",
        "Exponent must be a numeric constant for dimensional analysis.",
    )


def dimension_of(
    node: ast.AST,
    variables: dict,
    unknown: str | None,
    constraints: list | None = None,
) -> DimExpr:
    if isinstance(node, ast.Constant):
        return DimExpr()
    if isinstance(node, ast.Name):
        if node.id in variables:
            return DimExpr(dimension_vector(variables[node.id]))
        if unknown is not None and node.id == unknown:
            return DimExpr({}, Fraction(1))
        if node.id in CONSTANTS:
            return DimExpr()
        raise VerifyError(
            "UNKNOWN_VARIABLE",
            f"Variable {node.id!r} was not supplied.",
            f"Add a quantity for {node.id!r} or set solve_for to it.",
        )
    if isinstance(node, ast.UnaryOp):
        return dimension_of(node.operand, variables, unknown, constraints)
    if isinstance(node, ast.BinOp):
        if isinstance(node.op, (ast.Add, ast.Sub)):
            left = dimension_of(node.left, variables, unknown, constraints)
            right = dimension_of(node.right, variables, unknown, constraints)
            return left.require_same(right, "addition/subtraction", constraints)
        if isinstance(node.op, ast.Mult):
            return dimension_of(node.left, variables, unknown, constraints).multiply(
                dimension_of(node.right, variables, unknown, constraints)
            )
        if isinstance(node.op, ast.Div):
            return dimension_of(node.left, variables, unknown, constraints).divide(
                dimension_of(node.right, variables, unknown, constraints)
            )
        if isinstance(node.op, ast.Pow):
            exponent_dim = dimension_of(node.right, variables, unknown, constraints)
            base_dim = dimension_of(node.left, variables, unknown, constraints)
            if exponent_dim.vector or exponent_dim.unknown_coeff:
                if exponent_dim.unknown_coeff and constraints is not None:
                    DimExpr().require_same(
                        exponent_dim, "exponent", constraints
                    )
                    if not base_dim.vector and not base_dim.unknown_coeff:
                        # Dimensionless base, unknown exponent: 2**x.
                        return DimExpr()
                raise VerifyError(
                    "DIMENSIONAL_MISMATCH", "Exponent must be dimensionless."
                )
            exponent = _constant_exponent(node.right, variables)
            check_power_magnitude(2, exponent)
            if not base_dim.vector and not base_dim.unknown_coeff:
                # Fold a constant base so nested towers are rejected
                # before any huge number is built symbolically.
                try:
                    base_value = _constant_exponent(node.left, variables)
                except VerifyError as exc:
                    if exc.diagnostic.code == "EXPONENT_TOO_LARGE":
                        raise
                else:
                    check_power_magnitude(base_value, exponent)
            return base_dim.power(exponent)
    if isinstance(node, ast.Call):
        name = node.func.id  # validated earlier
        arg_dims = [
            dimension_of(arg, variables, unknown, constraints) for arg in node.args
        ]
        if name in {"sqrt", "cbrt"}:
            return arg_dims[0].power(Fraction(1, 2) if name == "sqrt" else Fraction(1, 3))
        if name == "abs":
            return arg_dims[0]
        if name in {"min", "max"}:
            result = arg_dims[0]
            for other in arg_dims[1:]:
                result = result.require_same(other, f"{name}()", constraints)
            return result
        if name == "atan2":
            arg_dims[0].require_same(arg_dims[1], "atan2()", constraints)
            return DimExpr()
        # Trig, inverse trig, hyperbolic, exp, log: dimensionless in/out.
        # An unknown inside fixes its dimension through the constraint.
        for dim in arg_dims:
            if dim.vector or dim.unknown_coeff:
                if dim.unknown_coeff and constraints is not None:
                    DimExpr().require_same(dim, f"{name}() argument", constraints)
                else:
                    raise VerifyError(
                        "DIMENSIONAL_MISMATCH",
                        f"{name}() requires a dimensionless argument.",
                    )
        return DimExpr()
    raise VerifyError("FORBIDDEN_SYNTAX", f"Unsupported syntax: {type(node).__name__}.")


def solve_unknown_dimension(
    lhs: DimExpr, rhs: DimExpr, constraints: list | None = None
) -> dict[str, Fraction] | None:
    """Return the unknown's required dimension, or None if inconsistent.

    lhs.vector + lhs.coeff * D = rhs.vector + rhs.coeff * D, plus any
    constraints recorded from addition/subtraction and transcendentals.
    Returns {} only when a constraint actually fixes D as dimensionless;
    an unconstrained unknown also yields {} here and is flagged by the
    caller, which knows whether constraints exist.
    """
    coeff_diff = lhs.unknown_coeff - rhs.unknown_coeff
    result: dict[str, Fraction] | None = None
    if coeff_diff != 0:
        result = {}
        names = set(lhs.vector) | set(rhs.vector)
        for name in names:
            diff = rhs.vector.get(name, Fraction(0)) - lhs.vector.get(
                name, Fraction(0)
            )
            value = diff / coeff_diff
            if value:
                result[name] = value
    elif lhs.vector != rhs.vector:
        return None
    for constraint in constraints or []:
        if result is None:
            result = constraint
        elif result != constraint:
            return None
    if result is None:
        return {}
    # Verify the equation balances with the inferred dimension.
    def resolved(dim: DimExpr) -> dict[str, Fraction]:
        vector = dict(dim.vector)
        for name, exp in result.items():
            vector[name] = vector.get(name, Fraction(0)) + dim.unknown_coeff * exp
            if vector[name] == 0:
                del vector[name]
        return vector

    if resolved(lhs) != resolved(rhs):
        return None
    return result


__all__ = [
    "DimExpr",
    "dimension_of",
    "dimension_vector",
    "dimensionality_str",
    "solve_unknown_dimension",
    "vector_to_str",
]
