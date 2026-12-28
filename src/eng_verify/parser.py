"""Safe expression parsing and numeric evaluation.

User expressions are parsed with the stdlib ``ast`` module and validated
against a strict whitelist. Nothing is ever executed as Python code and no
string is handed to a symbolic parser. The validated tree is walked by our
own evaluator, which carries Pint quantities so dimensions and offset
temperatures are checked at every operation.
"""

from __future__ import annotations

import ast
import math

from pint.errors import DimensionalityError, OffsetUnitCalculusError

from .errors import Diagnostic, VerifyError
from .units import (
    Q_,
    add_quantities,
    dimensionality_str,
    has_offset_unit,
    is_absolute_temperature,
    is_kelvin_absolute,
    is_temperature_delta,
    mark_temperature_delta,
    reject_offset_nonlinear,
    unit_names,
    ureg,
)

MAX_EXPRESSION_CHARS = 1000
MAX_AST_NODES = 200
MAX_AST_DEPTH = 25
MAX_EXPONENT = 1000

FUNCTIONS = {
    "sin", "cos", "tan", "asin", "acos", "atan", "atan2",
    "sinh", "cosh", "tanh", "sqrt", "cbrt", "exp",
    "log", "ln", "log10", "abs", "min", "max",
}
CONSTANTS = {"pi": math.pi, "e": math.e}

_ALLOWED_BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)


def check_power_magnitude(base, exponent) -> None:
    """Reject powers whose exponent or result magnitude is runaway.

    base/exponent may be int, float, or Fraction. Formatting never
    converts a huge exponent to float, so 10**400 cannot crash here.
    """
    if isinstance(base, complex) or isinstance(exponent, complex):
        raise VerifyError(
            "NUMERIC_ERROR",
            "Power base and exponent must be finite real numbers.",
            "Engineering quantities here must be real and finite; check "
            "for division by zero or a complex result.",
        )
    if isinstance(base, float) and not math.isfinite(base):
        raise VerifyError(
            "NUMERIC_ERROR",
            "Power base is not a finite real number.",
            "Engineering quantities here must be real and finite; check "
            "for division by zero or a complex result.",
        )
    try:
        exponent_value = float(exponent)
    except OverflowError:
        exponent_value = math.inf if exponent > 0 else -math.inf
    except (TypeError, ValueError) as exc:
        raise VerifyError(
            "NUMERIC_ERROR",
            "Power exponent is not a finite real number.",
            "Engineering quantities here must be real and finite.",
        ) from exc
    if abs(exponent_value) > MAX_EXPONENT:
        shown = f"{exponent_value:g}" if math.isfinite(exponent_value) else "huge"
        raise VerifyError(
            "EXPONENT_TOO_LARGE",
            f"Exponent {shown} exceeds the safety limit of {MAX_EXPONENT}.",
            "This guard stops runaway powers such as 9**9**9.",
        )
    if exponent_value == 0:
        return
    # Estimate log10(abs(base)) without float() on a huge Fraction.
    numerator = getattr(base, "numerator", None)
    if numerator is not None:
        log10_base = (
            numerator.bit_length() - base.denominator.bit_length()
        ) * math.log10(2)
    else:
        try:
            base_value = abs(float(base))
        except OverflowError:
            base_value = math.inf
        log10_base = math.log10(base_value) if base_value > 0 else 0.0
    if abs(exponent_value * log10_base) > MAX_EXPONENT:
        raise VerifyError(
            "EXPONENT_TOO_LARGE",
            "Power result magnitude exceeds the safety limit of "
            f"10**{MAX_EXPONENT}.",
            "This guard stops nested powers such as ((2**1000)**1000)**1000.",
        )
_ALLOWED_UNARYOPS = (ast.UAdd, ast.USub)


def parse_expression(expression: str) -> ast.Expression:
    if not isinstance(expression, str) or not expression.strip():
        raise VerifyError("INVALID_EXPRESSION", "Expression must be a non-empty string.")
    if len(expression) > MAX_EXPRESSION_CHARS:
        raise VerifyError(
            "EXPRESSION_TOO_LARGE",
            f"Expression is {len(expression)} characters; limit is {MAX_EXPRESSION_CHARS}.",
            "Split the calculation into smaller verified steps.",
        )
    if "__" in expression:
        raise VerifyError(
            "FORBIDDEN_SYNTAX",
            "Expressions containing '__' are rejected.",
            "Use plain variable names, numbers, + - * / ** and whitelisted functions.",
        )
    if "^" in expression:
        raise VerifyError(
            "FORBIDDEN_SYNTAX",
            "The '^' operator is not exponentiation here.",
            "Use '**' for powers, for example d**2 instead of d^2.",
        )
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise VerifyError(
            "INVALID_EXPRESSION",
            f"Could not parse expression {expression!r}: {exc.msg}.",
            "Use Python-style arithmetic: + - * / ** parentheses and function calls.",
        ) from exc
    nodes = list(ast.walk(tree))
    if len(nodes) > MAX_AST_NODES:
        raise VerifyError(
            "EXPRESSION_TOO_LARGE",
            f"Expression has {len(nodes)} syntax nodes; limit is {MAX_AST_NODES}.",
            "Split the calculation into smaller verified steps.",
        )
    _validate(tree, depth=0)
    return tree


def _validate(node: ast.AST, depth: int) -> None:
    if depth > MAX_AST_DEPTH:
        raise VerifyError(
            "EXPRESSION_TOO_DEEP",
            f"Expression nesting exceeds depth {MAX_AST_DEPTH}.",
            "Flatten the expression or split it into steps.",
        )
    if isinstance(node, ast.Expression):
        _validate(node.body, depth + 1)
    elif isinstance(node, ast.BinOp):
        if not isinstance(node.op, _ALLOWED_BINOPS):
            raise VerifyError(
                "FORBIDDEN_SYNTAX",
                f"Operator {type(node.op).__name__} is not allowed.",
                "Allowed operators: + - * / **.",
            )
        _validate(node.left, depth + 1)
        _validate(node.right, depth + 1)
    elif isinstance(node, ast.UnaryOp):
        if not isinstance(node.op, _ALLOWED_UNARYOPS):
            raise VerifyError(
                "FORBIDDEN_SYNTAX",
                f"Unary operator {type(node.op).__name__} is not allowed.",
                "Allowed unary operators: + and -.",
            )
        _validate(node.operand, depth + 1)
    elif isinstance(node, ast.Call):
        if node.keywords:
            raise VerifyError(
                "FORBIDDEN_SYNTAX",
                "Keyword arguments are not allowed in expressions.",
                "Pass positional arguments only.",
            )
        if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS:
            name = node.func.id if isinstance(node.func, ast.Name) else type(node.func).__name__
            raise VerifyError(
                "FORBIDDEN_SYNTAX",
                f"Function {name!r} is not whitelisted.",
                "Allowed functions: " + ", ".join(sorted(FUNCTIONS)) + ".",
            )
        name = node.func.id
        if name in {"min", "max"}:
            arity_ok = len(node.args) >= 1
            expected = "at least 1"
        elif name == "atan2":
            arity_ok = len(node.args) == 2
            expected = "2"
        elif name == "log":
            arity_ok = len(node.args) in {1, 2}
            expected = "1 or 2"
        else:
            arity_ok = len(node.args) == 1
            expected = "1"
        if not arity_ok:
            raise VerifyError(
                "INVALID_ARGUMENTS",
                f"{name}() expects {expected} argument(s), got {len(node.args)}.",
            )
        for arg in node.args:
            _validate(arg, depth + 1)
    elif isinstance(node, ast.Name):
        if "__" in node.id:
            raise VerifyError("FORBIDDEN_SYNTAX", f"Name {node.id!r} is rejected.")
    elif isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise VerifyError(
                "FORBIDDEN_SYNTAX",
                "Only numeric constants are allowed in expressions.",
            )
        try:
            finite = math.isfinite(float(node.value))
        except OverflowError:
            finite = False
        if not finite:
            raise VerifyError("NON_FINITE_VALUE", "Numeric constant is not finite.")
    else:
        raise VerifyError(
            "FORBIDDEN_SYNTAX",
            f"Syntax element {type(node).__name__} is not allowed.",
            "Use numbers, variable names, + - * / **, parentheses, and "
            "whitelisted functions only. No attributes, subscripts, lambdas, "
            "collections, comparisons, or comprehensions.",
        )


def expression_names(tree: ast.Expression) -> set[str]:
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
    return names - FUNCTIONS


class Evaluator:
    """Walk a validated AST carrying Pint quantities."""

    def __init__(self, variables: dict):
        self.variables = variables
        self.diagnostics: list[Diagnostic] = []

    @staticmethod
    def _derived_delta(result, *operands):
        # A product/quotient/power is a temperature difference only when
        # no operand was itself an absolute temperature; scaling 300 K
        # must not turn it into a delta.
        if any(
            is_absolute_temperature(q) or is_kelvin_absolute(q) for q in operands
        ):
            return result
        return mark_temperature_delta(result)

    def evaluate(self, tree: ast.Expression):
        result = self._eval(tree.body)
        magnitude = float(result.magnitude)
        if not math.isfinite(magnitude):
            raise VerifyError(
                "NON_FINITE_RESULT",
                f"Result is not finite: {result:~P}.",
                "Check for division by zero, overflow, or invalid function domains.",
            )
        return result

    def _eval(self, node: ast.AST):
        if isinstance(node, ast.Constant):
            return Q_(float(node.value), ureg.dimensionless)
        if isinstance(node, ast.Name):
            if node.id in self.variables:
                return self.variables[node.id]
            if node.id in CONSTANTS:
                return Q_(CONSTANTS[node.id], ureg.dimensionless)
            raise VerifyError(
                "UNKNOWN_VARIABLE",
                f"Variable {node.id!r} was not supplied in inputs.",
                f"Add an input named {node.id!r} with a quantity such as '10 mm'.",
            )
        if isinstance(node, ast.UnaryOp):
            operand = self._eval(node.operand)
            if isinstance(node.op, ast.USub):
                reject_offset_nonlinear(operand, "unary minus")
                return self._derived_delta(-operand, operand)
            return self._derived_delta(+operand, operand)
        if isinstance(node, ast.BinOp):
            return self._binop(node)
        if isinstance(node, ast.Call):
            return self._call(node)
        raise VerifyError("FORBIDDEN_SYNTAX", f"Unsupported syntax: {type(node).__name__}.")

    def _binop(self, node: ast.BinOp):
        if isinstance(node.op, (ast.Add, ast.Sub)):
            left = self._eval(node.left)
            right = self._eval(node.right)
            return add_quantities(left, right, subtract=isinstance(node.op, ast.Sub))

        if isinstance(node.op, ast.Pow):
            # Evaluate the exponent first so towers like 9**9**9 are rejected
            # by the exponent guard before any huge power is computed.
            exponent = self._eval(node.right)
            if str(exponent.dimensionality) != "dimensionless":
                raise VerifyError(
                    "DIMENSIONAL_MISMATCH",
                    f"Exponent must be dimensionless, got {exponent:~P} "
                    f"({dimensionality_str(exponent)}).",
                )
            exp_value = float(exponent.to_base_units().magnitude)
            if abs(exp_value) > MAX_EXPONENT:
                raise VerifyError(
                    "EXPONENT_TOO_LARGE",
                    f"Exponent {exp_value:g} exceeds the safety limit of {MAX_EXPONENT}.",
                    "This guard stops runaway powers such as 9**9**9. "
                    "Split the calculation if the exponent is genuinely needed.",
                )
            base = self._eval(node.left)
            reject_offset_nonlinear(base, "a power")
            try:
                result = base**exp_value
            except (OverflowError, ZeroDivisionError, ValueError, TypeError) as exc:
                raise VerifyError(
                    "NUMERIC_ERROR", f"Power operation failed: {exc}."
                ) from exc
            if isinstance(result.magnitude, complex):
                raise VerifyError(
                    "NUMERIC_ERROR",
                    "Power operation produced a complex result; engineering "
                    "quantities here must be real.",
                )
            return self._derived_delta(result, base)

        left = self._eval(node.left)
        right = self._eval(node.right)
        if isinstance(node.op, ast.Mult):
            reject_offset_nonlinear(left, "multiplication")
            reject_offset_nonlinear(right, "multiplication")
            return self._derived_delta(left * right, left, right)
        if isinstance(node.op, ast.Div):
            reject_offset_nonlinear(left, "division")
            reject_offset_nonlinear(right, "division")
            if float(right.magnitude) == 0.0:
                raise VerifyError(
                    "DIVISION_BY_ZERO",
                    "Division by zero in expression.",
                    "Check the denominator inputs; a zero denominator usually "
                    "means a missing or mis-scaled value.",
                )
            return self._derived_delta(left / right, left, right)
        raise VerifyError("FORBIDDEN_SYNTAX", "Unsupported operator.")

    def _dimensionless_value(self, quantity, func: str) -> float:
        if str(quantity.dimensionality) != "dimensionless":
            raise VerifyError(
                "DIMENSIONAL_MISMATCH",
                f"{func}() requires a dimensionless argument, got {quantity:~P} "
                f"({dimensionality_str(quantity)}).",
                "Divide by a reference value with the same units first, "
                "for example log(P / P_ref).",
            )
        return float(quantity.to_base_units().magnitude)

    def _angle_radians(self, quantity, func: str) -> float:
        # Angles are dimensionless in Pint; degree/radian units convert cleanly.
        if str(quantity.dimensionality) != "dimensionless":
            raise VerifyError(
                "DIMENSIONAL_MISMATCH",
                f"{func}() requires an angle, got {quantity:~P} "
                f"({dimensionality_str(quantity)}).",
                "Pass an angle in deg or rad, for example sin(30 deg) via an input.",
            )
        if unit_names(quantity) & {
            "degree", "radian", "arcminute", "arcsecond", "revolution",
        }:
            return float(quantity.to(ureg.radian).magnitude)
        value = float(quantity.to_base_units().magnitude)
        if abs(value) > 2 * math.pi:
            self.diagnostics.append(
                Diagnostic(
                    severity="WARN",
                    code="AMBIGUOUS_ANGLE_UNIT",
                    message=(
                        f"{func}() received a bare dimensionless value {value:g} "
                        "larger than 2*pi; it was treated as radians."
                    ),
                    hint="If the value is in degrees, pass it with a unit, "
                    "for example an input of '270 deg', to remove ambiguity.",
                )
            )
        return value

    def _call(self, node: ast.Call):
        name = node.func.id

        args = [self._eval(arg) for arg in node.args]

        try:
            if name in {"sin", "cos", "tan"}:
                reject_offset_nonlinear(args[0], f"{name}()")
                fn = {"sin": math.sin, "cos": math.cos, "tan": math.tan}[name]
                return Q_(fn(self._angle_radians(args[0], name)), ureg.dimensionless)
            if name in {"asin", "acos", "atan"}:
                value = self._dimensionless_value(args[0], name)
                fn = {"asin": math.asin, "acos": math.acos, "atan": math.atan}[name]
                return Q_(fn(value), ureg.radian)
            if name == "atan2":
                reject_offset_nonlinear(args[0], "atan2()")
                reject_offset_nonlinear(args[1], "atan2()")
                if str(args[0].dimensionality) != str(args[1].dimensionality):
                    raise VerifyError(
                        "DIMENSIONAL_MISMATCH",
                        "atan2() arguments must share dimensions, got "
                        f"{dimensionality_str(args[0])} and {dimensionality_str(args[1])}.",
                    )
                y = float(args[0].to_base_units().magnitude)
                x = float(args[1].to_base_units().magnitude)
                return Q_(math.atan2(y, x), ureg.radian)
            if name in {"sinh", "cosh", "tanh"}:
                value = self._dimensionless_value(args[0], name)
                fn = {"sinh": math.sinh, "cosh": math.cosh, "tanh": math.tanh}[name]
                return Q_(fn(value), ureg.dimensionless)
            if name == "exp":
                return Q_(math.exp(self._dimensionless_value(args[0], name)), ureg.dimensionless)
            if name in {"log", "ln", "log10"}:
                value = self._dimensionless_value(args[0], name)
                if value <= 0:
                    raise VerifyError(
                        "NUMERIC_ERROR", f"{name}() of a non-positive value {value:g}."
                    )
                if name == "log10":
                    result = math.log10(value)
                elif name == "log" and len(args) == 2:
                    base = self._dimensionless_value(args[1], name)
                    result = math.log(value, base)
                else:
                    result = math.log(value)
                return Q_(result, ureg.dimensionless)
            if name == "sqrt":
                reject_offset_nonlinear(args[0], "sqrt()")
                if float(args[0].magnitude) < 0:
                    raise VerifyError("NUMERIC_ERROR", "sqrt() of a negative value.")
                return self._derived_delta(args[0] ** 0.5, args[0])
            if name == "cbrt":
                reject_offset_nonlinear(args[0], "cbrt()")
                magnitude = float(args[0].magnitude)
                root = math.copysign(abs(magnitude) ** (1.0 / 3.0), magnitude)
                return Q_(root, args[0].units ** (1.0 / 3.0))
            if name == "abs":
                if is_absolute_temperature(args[0]) or has_offset_unit(args[0]):
                    reject_offset_nonlinear(args[0], "abs()")
                return self._derived_delta(abs(args[0]), args[0])
            if name in {"min", "max"}:
                if any(has_offset_unit(arg) for arg in args) and not all(
                    has_offset_unit(arg) for arg in args
                ):
                    raise VerifyError(
                        "OFFSET_UNIT_IN_NONLINEAR_OP",
                        f"{name}() cannot mix absolute temperatures with "
                        "temperature differences.",
                        "Convert absolute temperatures to kelvin, or compare "
                        "differences with differences.",
                    )
                first = args[0]
                converted = []
                for arg in args:
                    if str(arg.dimensionality) != str(first.dimensionality):
                        raise VerifyError(
                            "DIMENSIONAL_MISMATCH",
                            f"{name}() arguments must share dimensions.",
                        )
                    try:
                        converted.append(arg.to(first.units))
                    except Exception as exc:
                        raise VerifyError(
                            "DIMENSIONAL_MISMATCH",
                            f"{name}() arguments cannot be compared: {exc}.",
                        ) from exc
                pick = min if name == "min" else max
                picked = pick(converted, key=lambda q: float(q.magnitude))
                if all(is_temperature_delta(arg) for arg in args):
                    return mark_temperature_delta(picked)
                return picked
        except VerifyError:
            raise
        except OffsetUnitCalculusError as exc:
            raise VerifyError(
                "OFFSET_UNIT_IN_NONLINEAR_OP", f"{name}() failed: {exc}.",
                "Use delta_degC for differences or convert absolute "
                "temperatures to kelvin first.",
            ) from exc
        except DimensionalityError as exc:
            raise VerifyError(
                "DIMENSIONAL_MISMATCH", f"{name}() failed: {exc}."
            ) from exc
        except (ValueError, OverflowError, ZeroDivisionError, TypeError) as exc:
            raise VerifyError(
                "NUMERIC_ERROR", f"{name}() failed: {exc}."
            ) from exc
        raise VerifyError("FORBIDDEN_SYNTAX", f"Function {name!r} is not whitelisted.")
