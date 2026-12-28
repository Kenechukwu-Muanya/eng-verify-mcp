"""The three verification tools: verify_calculation, check_equation,
convert_quantity. Pure functions returning JSON-ready dicts; the MCP server
and CLI are thin wrappers over these.
"""

from __future__ import annotations

import ast
import itertools
import math
from fractions import Fraction

from pint.errors import DimensionalityError, OffsetUnitCalculusError
from pydantic import ValidationError

from .bounds import check_bounds
from .dimensions import dimension_of, solve_unknown_dimension, vector_to_str
from .errors import Diagnostic, VerifyError, aggregate_status
from .parser import Evaluator, expression_names, parse_expression
from .schemas import Bounds, CheckEquationRequest, ConvertQuantityRequest, VerifyCalculationRequest
from .symbolic import solve_symbolically
from .units import (
    Q_,
    convert_quantity_value,
    dimensionality_str,
    is_absolute_temperature,
    is_kelvin_absolute,
    is_temperature_delta,
    parse_quantity,
    parse_unit,
    ureg,
)

MAX_CORNER_INPUTS = 8


def _error_payload(exc: VerifyError, extra: dict | None = None) -> dict:
    payload = {
        "status": exc.diagnostic.severity if exc.diagnostic.severity in {"FAIL", "ERROR"} else "ERROR",
        "diagnostics": [exc.diagnostic.to_dict()],
    }
    if extra:
        payload.update(extra)
    return payload


def _validation_error(exc: ValidationError, extra: dict | None = None) -> dict:
    messages = "; ".join(
        f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()
    )
    if extra is None:
        extra = {
            "computed": None,
            "dimensional_check": {"consistent": False, "dimensionality": None},
            "bounds_check": None,
            "claim_check": None,
        }
    return _error_payload(
        VerifyError(
            "INVALID_REQUEST",
            f"Request validation failed: {messages}.",
            "Check field names and types against the tool schema. "
            "Valid bounds keys: min, max, typical, abs_min, abs_max, "
            "derating_factor, safety_factor.",
        ),
        extra,
    )


def _parse_inputs(inputs: dict) -> dict:
    parsed = {}
    for name, spec in (inputs or {}).items():
        if not isinstance(name, str) or not name.isidentifier() or "__" in name:
            raise VerifyError(
                "INVALID_INPUT_NAME",
                f"Input name {name!r} is not a valid variable name.",
                "Use names like F, L, R1, T_amb.",
            )
        parsed[name] = parse_quantity(spec)
    return parsed


def _display_unit(computed, output_unit: str | None):
    if output_unit:
        unit = parse_unit(output_unit)
        try:
            converted = computed.to(unit)
        except (DimensionalityError, OffsetUnitCalculusError) as exc:
            raise VerifyError(
                "OUTPUT_UNIT_MISMATCH",
                f"Computed result {computed:~P} cannot be expressed in "
                f"{output_unit!r} ({dimensionality_str(computed)}).",
                "Choose an output_unit with matching dimensions.",
            ) from exc
        return unit, converted
    base = computed.to_base_units()
    return base.units, base


def verify_calculation(
    expression: str,
    inputs: dict | None = None,
    output_unit: str | None = None,
    claimed_result=None,
    rel_tol: float = 1e-4,
    abs_tol: float = 0.0,
    bounds: dict | Bounds | None = None,
) -> dict:
    if isinstance(claimed_result, bool):
        return _error_payload(
            VerifyError(
                "INVALID_QUANTITY",
                "Boolean is not a valid claimed result.",
                "Give the claimed result as a quantity string, for example '100 MPa'.",
            ),
            {
                "computed": None,
                "dimensional_check": {"consistent": False, "dimensionality": None},
                "bounds_check": None,
                "claim_check": None,
            },
        )
    try:
        request = VerifyCalculationRequest(
            expression=expression,
            inputs=inputs or {},
            output_unit=output_unit,
            claimed_result=claimed_result,
            rel_tol=rel_tol,
            abs_tol=abs_tol,
            bounds=bounds,
        )
    except ValidationError as exc:
        return _validation_error(exc)

    diagnostics: list[Diagnostic] = []
    try:
        tree = parse_expression(request.expression)
        parsed = _parse_inputs(request.inputs)
        variables = {name: item.quantity for name, item in parsed.items()}
        evaluator = Evaluator(variables)
        computed_q = evaluator.evaluate(tree)
        diagnostics.extend(evaluator.diagnostics)
        display_unit, display_q = _display_unit(computed_q, request.output_unit)
    except VerifyError as exc:
        payload = _error_payload(exc, {"computed": None, "bounds_check": None, "claim_check": None})
        payload["dimensional_check"] = {
            "consistent": False,
            "dimensionality": None,
        }
        return payload

    unit_label = f"{display_unit:~P}" if str(display_unit) != "dimensionless" else "dimensionless"
    nominal = float(display_q.magnitude)

    uncertain = [name for name, item in parsed.items() if item.has_tolerance]
    worst_min = worst_max = nominal
    if uncertain and len(uncertain) <= MAX_CORNER_INPUTS:
        corner_values = []
        for signs in itertools.product([-1, 1], repeat=len(uncertain)):
            corner_vars = dict(variables)
            for name, sign in zip(uncertain, signs, strict=True):
                item = parsed[name]
                corner_vars[name] = Q_(
                    float(item.quantity.magnitude) + sign * item.tol_abs,
                    item.quantity.units,
                )
            try:
                corner_q = Evaluator(corner_vars).evaluate(tree)
                corner_values.append(float(corner_q.to(display_unit).magnitude))
            except VerifyError as exc:
                diagnostics.append(Diagnostic(
                    "FAIL", "TOLERANCE_CORNER_ERROR",
                    f"A tolerance corner could not be evaluated: {exc.diagnostic.message}",
                    exc.diagnostic.hint,
                ))
            except (DimensionalityError, OffsetUnitCalculusError):
                diagnostics.append(Diagnostic(
                    "FAIL", "TOLERANCE_CORNER_ERROR",
                    "A tolerance corner produced incompatible dimensions.",
                ))
        if corner_values:
            worst_min = min([nominal, *corner_values])
            worst_max = max([nominal, *corner_values])
    elif len(uncertain) > MAX_CORNER_INPUTS:
        # Linear sensitivity fallback: perturb each uncertain input by its
        # tolerance, sum absolute output deltas for a conservative band.
        deltas = []
        for name in uncertain:
            item = parsed[name]
            side_deltas = []
            for sign in (1, -1):
                perturbed = dict(variables)
                perturbed[name] = Q_(
                    float(item.quantity.magnitude) + sign * item.tol_abs,
                    item.quantity.units,
                )
                try:
                    value = float(
                        Evaluator(perturbed).evaluate(tree).to(display_unit).magnitude
                    )
                    side_deltas.append(abs(value - nominal))
                except VerifyError as exc:
                    diagnostics.append(Diagnostic(
                        "FAIL", "TOLERANCE_CORNER_ERROR",
                        f"Sensitivity perturbation for {name} could not be "
                        f"evaluated: {exc.diagnostic.message}",
                        exc.diagnostic.hint,
                    ))
                except (DimensionalityError, OffsetUnitCalculusError):
                    diagnostics.append(Diagnostic(
                        "FAIL", "TOLERANCE_CORNER_ERROR",
                        f"Sensitivity perturbation for {name} produced "
                        "incompatible dimensions.",
                    ))
            if side_deltas:
                deltas.append(max(side_deltas))
        linear_band = sum(deltas)
        rss_band = math.sqrt(sum(d * d for d in deltas))
        worst_min = nominal - linear_band
        worst_max = nominal + linear_band
        diagnostics.append(Diagnostic(
            "INFO", "TOLERANCE_FALLBACK",
            f"{len(uncertain)} uncertain inputs exceed the {MAX_CORNER_INPUTS}-input "
            "corner limit; worst case estimated by linear sensitivity "
            f"(band +/-{linear_band:g} {unit_label}, RSS band +/-{rss_band:g}).",
            "Reduce uncertain inputs or split the calculation for exact corners.",
        ))

    computed = {
        "value": nominal,
        "unit": unit_label,
        "si_value": float(computed_q.to_base_units().magnitude),
        "si_unit": f"{computed_q.to_base_units().units:~P}",
        "dimensionality": dimensionality_str(computed_q),
        "worst_case_min": worst_min,
        "worst_case_max": worst_max,
    }
    dimensional_check = {
        "consistent": True,
        "dimensionality": dimensionality_str(computed_q),
    }

    claim_check = None
    if request.claimed_result is not None:
        claim_check = {"claimed": str(request.claimed_result)}
        try:
            if isinstance(request.claimed_result, bool):
                raise VerifyError(
                    "INVALID_QUANTITY", "Boolean is not a valid claimed result."
                )
            if isinstance(request.claimed_result, (int, float)):
                if (
                    request.output_unit is None
                    and str(computed_q.dimensionality) != "dimensionless"
                ):
                    raise VerifyError(
                        "INVALID_QUANTITY",
                        "A bare numeric claimed_result has no unit, and no "
                        "output_unit was given to read it in.",
                        "Give the claim as a quantity string such as "
                        "'100 MPa', or set output_unit explicitly.",
                    )
                claimed_q = Q_(float(request.claimed_result), display_unit)
            else:
                claimed_q = parse_quantity(request.claimed_result).quantity
            if claimed_q.dimensionality != computed_q.dimensionality:
                claim_check.update({
                    "matches": False,
                    "claimed_value": float(claimed_q.magnitude),
                    "claimed_unit": f"{claimed_q.units:~P}",
                    "rel_error": None,
                })
                diagnostics.append(Diagnostic(
                    "FAIL", "CLAIM_UNIT_MISMATCH",
                    f"Claimed result {claimed_q:~P} has dimensions "
                    f"{dimensionality_str(claimed_q)}, computed result has "
                    f"{dimensionality_str(computed_q)}.",
                    "Fix the claimed unit; a dimension mismatch usually means "
                    "a dropped or extra factor in the original calculation.",
                ))
            else:
                try:
                    claimed_value = float(claimed_q.to(display_unit).magnitude)
                except (DimensionalityError, OffsetUnitCalculusError):
                    claim_check.update({
                        "matches": False,
                        "claimed_value": float(claimed_q.magnitude),
                        "claimed_unit": f"{claimed_q.units:~P}",
                        "rel_error": None,
                    })
                    diagnostics.append(Diagnostic(
                        "FAIL", "CLAIM_UNIT_MISMATCH",
                        f"Claimed result {claimed_q:~P} cannot be expressed "
                        f"in {unit_label}; absolute temperatures and "
                        "temperature differences are not interchangeable.",
                        "Use delta_degC for a temperature difference, or "
                        "degC/K for an absolute temperature, consistently.",
                    ))
                    claimed_value = None
                abs_error = (
                    abs(claimed_value - nominal) if claimed_value is not None else None
                )
                rel_error = (
                    abs_error / abs(nominal)
                    if nominal != 0 and abs_error is not None
                    else (0.0 if abs_error == 0 else None)
                )
                matches = claimed_value is not None and abs_error <= max(
                    request.abs_tol, request.rel_tol * abs(nominal)
                )
                claim_check.update({
                    "matches": matches,
                    "claimed_value": claimed_value,
                    "claimed_unit": unit_label,
                    "abs_error": abs_error,
                    "rel_error": rel_error,
                    "rel_tol": request.rel_tol,
                    "abs_tol": request.abs_tol,
                })
                if not matches and claimed_value is not None:
                    rel_text = (
                        f"relative error {rel_error:.3g}"
                        if rel_error is not None
                        else "computed value is zero"
                    )
                    diagnostics.append(Diagnostic(
                        "FAIL", "CLAIM_MISMATCH",
                        f"Claimed {claimed_value:g} {unit_label} but computed "
                        f"{nominal:g} {unit_label} ({rel_text}).",
                        "Recompute with the verified value; check unit "
                        "prefixes (mm vs m, MPa vs Pa) and dropped factors.",
                    ))
        except VerifyError as exc:
            diagnostics.append(exc.diagnostic)
            claim_check["matches"] = False

    bounds_check = None
    if request.bounds is not None:
        try:
            bounds_check = check_bounds(
                nominal, worst_min, worst_max, display_unit, unit_label,
                request.bounds, diagnostics,
            )
        except VerifyError as exc:
            diagnostics.append(exc.diagnostic)
            bounds_check = {"unit": unit_label}

    return {
        "status": aggregate_status(diagnostics),
        "computed": computed,
        "dimensional_check": dimensional_check,
        "bounds_check": bounds_check,
        "claim_check": claim_check,
        "diagnostics": [d.to_dict() for d in diagnostics],
    }


_BASE_UNITS = {
    "mass": "kilogram",
    "length": "meter",
    "time": "second",
    "temperature": "kelvin",
    "current": "ampere",
    "amount_of_substance": "mole",
    "luminosity": "candela",
}


def _unit_from_dimension(vector: dict[str, Fraction]):
    if not vector:
        return ureg.dimensionless
    parts = []
    for name, exp in sorted(vector.items()):
        base = _BASE_UNITS.get(name, name)
        parts.append(f"{base}**({exp.numerator}/{exp.denominator})" if exp.denominator != 1 else f"{base}**{exp.numerator}")
    return ureg.Unit(" * ".join(parts))


def _offset_category(node, quantities, unknown: str | None = None) -> str:
    """Classify a subtree as offset/kelvin_abs/delta/unknown/other.

    check_equation substitutes SI magnitudes for symbolic solving, which
    would silently turn 20 degC into 293.15 K inside a product. This scan
    applies the same offset rules as the numeric evaluator before that.
    """
    if isinstance(node, ast.Name):
        quantity = quantities.get(node.id)
        if quantity is None:
            return "unknown" if node.id == unknown else "other"
        if is_absolute_temperature(quantity):
            return "offset"
        if is_temperature_delta(quantity):
            return "delta"
        if is_kelvin_absolute(quantity):
            return "kelvin_abs"
        return "other"
    if isinstance(node, ast.Constant):
        return "other"
    if isinstance(node, ast.UnaryOp):
        category = _offset_category(node.operand, quantities, unknown)
        if isinstance(node.op, ast.USub) and category == "offset":
            raise VerifyError(
                "OFFSET_UNIT_IN_NONLINEAR_OP",
                "Unary minus on an absolute temperature is ambiguous.",
                "Use delta_degC for differences or convert to kelvin first.",
            )
        return category
    if isinstance(node, ast.BinOp):
        left = _offset_category(node.left, quantities, unknown)
        right = _offset_category(node.right, quantities, unknown)
        if isinstance(node.op, (ast.Add, ast.Sub)):
            subtract = isinstance(node.op, ast.Sub)
            absolute = {"offset", "kelvin_abs"}
            if left in absolute and right in absolute:
                if subtract:
                    return "delta"
                if left == "kelvin_abs" and right == "kelvin_abs":
                    # Kelvin is a ratio scale; K + K stays absolute.
                    return "kelvin_abs"
                raise VerifyError(
                    "OFFSET_UNIT_ADDITION_ERROR",
                    "Cannot add an offset temperature to an absolute "
                    "temperature.",
                    "Add a temperature difference instead, for example "
                    "'10 delta_degC' or a computed delta such as P * R_th. "
                    "Kelvin plus kelvin is allowed.",
                )
            if left in absolute and right == "delta":
                return left
            if right in absolute and left == "delta":
                if subtract:
                    raise VerifyError(
                        "OFFSET_UNIT_ADDITION_ERROR",
                        "Cannot subtract an absolute temperature from a "
                        "temperature difference.",
                        "Subtract absolute from absolute to get a delta, or "
                        "convert the absolute temperature to kelvin first.",
                    )
                return right
            if left == "delta" and right == "delta":
                return "delta"
            if "unknown" in {left, right}:
                other = right if left == "unknown" else left
                negated_unknown = any(
                    isinstance(side, ast.UnaryOp)
                    and isinstance(side.op, ast.USub)
                    and isinstance(side.operand, ast.Name)
                    and side.operand.id == unknown
                    for side in (node.left, node.right)
                )
                if not subtract and negated_unknown and other in absolute:
                    return "delta"
                if other in absolute:
                    # offset - unknown and unknown - offset are deltas
                    # (the unknown is the other absolute temperature);
                    # adding an unknown difference keeps the absolute.
                    return "delta" if subtract else other
                if other == "delta":
                    return "delta"
                return "unknown"
            if left == "delta" or right == "delta":
                return "delta"
            return "other"
        if left == "offset" or right == "offset":
            raise VerifyError(
                "OFFSET_UNIT_IN_NONLINEAR_OP",
                "Absolute temperature (degC/degF) used in multiplication, "
                "division, or a power.",
                "Convert to kelvin first (for example 25 degC = 298.15 K) "
                "before using it in products, quotients, or powers such "
                "as T**4. Temperature differences use delta_degC.",
            )
        return "other"
    if isinstance(node, ast.Call):
        categories = [
            _offset_category(arg, quantities, unknown) for arg in node.args
        ]
        if "offset" in categories:
            raise VerifyError(
                "OFFSET_UNIT_IN_NONLINEAR_OP",
                f"Absolute temperature passed to {node.func.id}().",
                "Convert to kelvin first, or use delta_degC for differences.",
            )
        return "delta" if "delta" in categories else "other"
    return "other"



def _unknown_is_delta(lhs, rhs, lhs_category, rhs_category, unknown) -> bool:
    # T_j = T_amb + dT: the unknown added to an absolute, equated to an
    # absolute, can only be the difference. Same for T_j - dT = T_amb.
    if unknown is None:
        return False
    absolute = {"offset", "kelvin_abs"}
    for side, side_category, other_category in (
        (lhs, lhs_category, rhs_category),
        (rhs, rhs_category, lhs_category),
    ):
        if other_category not in absolute or side_category not in absolute:
            continue
        if not isinstance(side, ast.BinOp):
            continue
        operands = (side.left, side.right)
        unknown_side = [
            isinstance(item, ast.Name) and item.id == unknown
            for item in operands
        ]
        if not any(unknown_side):
            continue
        if isinstance(side.op, ast.Add):
            return True
        if isinstance(side.op, ast.Sub) and unknown_side[1]:
            return True
    return False


def check_equation(
    equation: str,
    variables: dict | None = None,
    solve_for: str | None = None,
    reference_expression: str | None = None,
    output_unit: str | None = None,
    rel_tol: float = 1e-6,
) -> dict:
    try:
        request = CheckEquationRequest(
            equation=equation,
            variables=variables or {},
            solve_for=solve_for,
            reference_expression=reference_expression,
            output_unit=output_unit,
            rel_tol=rel_tol,
        )
    except ValidationError as exc:
        return _validation_error(exc, {
            "dimensionally_consistent": False,
            "lhs_dimensionality": None,
            "rhs_dimensionality": None,
            "symbolic_solutions": [],
            "numeric_solutions": [],
        })

    diagnostics: list[Diagnostic] = []
    base_payload = {
        "dimensionally_consistent": False,
        "lhs_dimensionality": None,
        "rhs_dimensionality": None,
        "symbolic_solutions": [],
        "numeric_solutions": [],
    }
    try:
        text = request.equation.strip()
        if any(op in text for op in ("==", "<=", ">=", "!=")) or text.count("=") != 1:
            raise VerifyError(
                "INVALID_EQUATION",
                "Equation must contain exactly one '=' separating LHS and RHS.",
                "Use the form 'V_drop = 2*I*rho*L/A'.",
            )
        lhs_text, rhs_text = [part.strip() for part in text.split("=", 1)]
        lhs_tree = parse_expression(lhs_text)
        rhs_tree = parse_expression(rhs_text)
        parsed = _parse_inputs(request.variables)
        quantities = {name: item.quantity for name, item in parsed.items()}

        unknown = request.solve_for
        lhs_category = _offset_category(lhs_tree.body, quantities, unknown)
        rhs_category = _offset_category(rhs_tree.body, quantities, unknown)
        constraints: list = []
        lhs_dim = dimension_of(lhs_tree.body, quantities, unknown, constraints)
        rhs_dim = dimension_of(rhs_tree.body, quantities, unknown, constraints)
        base_payload["lhs_dimensionality"] = vector_to_str(lhs_dim.vector)
        base_payload["rhs_dimensionality"] = vector_to_str(rhs_dim.vector)

        unknown_dimension = None
        if unknown is not None and unknown not in quantities:
            appears = unknown in (
                expression_names(lhs_tree) | expression_names(rhs_tree)
            )
            coeff_diff = lhs_dim.unknown_coeff - rhs_dim.unknown_coeff
            if not appears or (coeff_diff == 0 and not constraints):
                raise VerifyError(
                    "UNCONSTRAINED_UNKNOWN",
                    f"Unknown {unknown!r} is not constrained by the equation; "
                    "its dimension and value cannot be derived.",
                    "Check the variable name, or supply a value for it in "
                    "variables.",
                )
            unknown_dimension = solve_unknown_dimension(lhs_dim, rhs_dim, constraints)
            consistent = unknown_dimension is not None
            if consistent:
                base_payload["unknown_dimension"] = vector_to_str(unknown_dimension)
        else:
            consistent = (
                lhs_dim.vector == rhs_dim.vector
                and lhs_dim.unknown_coeff == rhs_dim.unknown_coeff
            )
        base_payload["dimensionally_consistent"] = consistent
        if not consistent:
            diagnostics.append(Diagnostic(
                "ERROR", "DIMENSIONAL_MISMATCH",
                f"Equation is dimensionally inconsistent: LHS is "
                f"{vector_to_str(lhs_dim.vector)}, RHS is "
                f"{vector_to_str(rhs_dim.vector)}.",
                "Check for a missing factor or wrong exponent; both sides "
                "must carry identical dimensions.",
            ))
            return {
                "status": "ERROR",
                **base_payload,
                "diagnostics": [d.to_dict() for d in diagnostics],
            }

        numeric_solutions: list[dict] = []
        symbolic_solutions: list[str] = []
        solved_quantity = None
        solved_quantities: list = []

        if unknown is not None:
            substitutions = {
                name: float(q.to_base_units().magnitude)
                for name, q in quantities.items()
            }
            symbolic_solutions, numeric_values = solve_symbolically(
                lhs_tree.body, rhs_tree.body, unknown, substitutions
            )
            base_payload["symbolic_solutions"] = symbolic_solutions
            if not numeric_values:
                diagnostics.append(Diagnostic(
                    "FAIL", "NO_NUMERIC_SOLUTION",
                    f"No real numeric solution found for {unknown!r} with the "
                    "supplied variables.",
                    "Supply all other variables, or check the equation has a "
                    "real solution in the physical range.",
                ))
            # Unit for solved values: output_unit, else inferred SI dimension,
            # else the supplied variable's own unit.
            if request.output_unit:
                target_unit = parse_unit(request.output_unit)
            elif unknown_dimension is not None:
                target_unit = _unit_from_dimension(unknown_dimension)
            elif unknown in quantities:
                target_unit = quantities[unknown].units
            else:
                target_unit = ureg.dimensionless
            solved_delta = (
                isinstance(lhs_tree.body, ast.Name)
                and lhs_tree.body.id == unknown
                and rhs_category == "delta"
            ) or (
                isinstance(rhs_tree.body, ast.Name)
                and rhs_tree.body.id == unknown
                and lhs_category == "delta"
            ) or (
                unknown in quantities
                and is_temperature_delta(quantities[unknown])
            ) or _unknown_is_delta(
                lhs_tree.body, rhs_tree.body,
                lhs_category, rhs_category, unknown,
            )
            if solved_delta and (
                unknown_dimension == {"temperature": Fraction(1)}
                or unknown in quantities
            ):
                # SI magnitude is a kelvin difference; stamping it kelvin
                # would let output_unit degC shift it by 273.15.
                si_unit = ureg.delta_degC
            elif unknown_dimension is not None:
                si_unit = _unit_from_dimension(unknown_dimension)
            elif unknown in quantities:
                # Symbolic values are SI magnitudes; stamp them with the
                # supplied variable's base unit, not its display unit.
                si_unit = quantities[unknown].to_base_units().units
            else:
                si_unit = target_unit
            for value in numeric_values:
                si_q = Q_(value, si_unit)
                try:
                    shown = si_q.to(target_unit)
                except (DimensionalityError, OffsetUnitCalculusError) as exc:
                    base_payload["dimensionally_consistent"] = False
                    raise VerifyError(
                        "OUTPUT_UNIT_MISMATCH",
                        f"Solved {unknown} has dimensions "
                        f"{dimensionality_str(si_q)}, incompatible with "
                        f"output_unit {request.output_unit!r}.",
                    ) from exc
                numeric_solutions.append({
                    "value": float(shown.magnitude),
                    "unit": f"{shown.units:~P}",
                    "si_value": float(si_q.to_base_units().magnitude),
                })
                solved_quantities.append(si_q)
                if solved_quantity is None:
                    solved_quantity = si_q
            base_payload["numeric_solutions"] = numeric_solutions
        else:
            # No solve target: both sides must evaluate and agree.
            lhs_q = Evaluator(quantities).evaluate(lhs_tree)
            rhs_q = Evaluator(quantities).evaluate(rhs_tree)
            lhs_si = float(lhs_q.to_base_units().magnitude)
            rhs_si = float(rhs_q.to_base_units().magnitude)
            scale = max(abs(lhs_si), abs(rhs_si), 1e-300)
            if abs(lhs_si - rhs_si) / scale > max(request.rel_tol, 1e-9):
                diagnostics.append(Diagnostic(
                    "FAIL", "EQUATION_NOT_SATISFIED",
                    f"LHS evaluates to {lhs_q:~P} but RHS to {rhs_q:~P}.",
                    "The supplied values do not satisfy the equation; check "
                    "for a wrong value or a missing factor.",
                ))
            base_payload["lhs_value"] = {
                "value": float(lhs_q.magnitude), "unit": f"{lhs_q.units:~P}"
            }
            base_payload["rhs_value"] = {
                "value": float(rhs_q.magnitude), "unit": f"{rhs_q.units:~P}"
            }
            solved_quantity = lhs_q
            solved_quantities = [lhs_q]

        if request.reference_expression:
            ref_tree = parse_expression(request.reference_expression)
            ref_vars = dict(quantities)
            if unknown is not None and solved_quantity is not None:
                ref_vars[unknown] = solved_quantity
            ref_q = Evaluator(ref_vars).evaluate(ref_tree)
            compare_q = solved_quantity
            if solved_quantities and ref_q.dimensionality == solved_quantities[0].dimensionality:
                ref_si = float(ref_q.to_base_units().magnitude)
                for candidate in solved_quantities:
                    cand_si = float(candidate.to_base_units().magnitude)
                    scale = max(abs(ref_si), abs(cand_si), 1e-300)
                    if abs(ref_si - cand_si) / scale <= max(request.rel_tol, 1e-9):
                        compare_q = candidate
                        break
            if compare_q is None:
                diagnostics.append(Diagnostic(
                    "WARN", "REFERENCE_NOT_COMPARED",
                    "Reference expression evaluated but there was no solved "
                    "value to compare it against.",
                ))
            elif ref_q.dimensionality != compare_q.dimensionality:
                diagnostics.append(Diagnostic(
                    "FAIL", "REFERENCE_MISMATCH",
                    f"Reference expression gives {ref_q:~P} "
                    f"({dimensionality_str(ref_q)}), expected dimensions "
                    f"{dimensionality_str(compare_q)}.",
                    "The reference formula does not describe the same quantity.",
                ))
            else:
                ref_si = float(ref_q.to_base_units().magnitude)
                cmp_si = float(compare_q.to_base_units().magnitude)
                scale = max(abs(ref_si), abs(cmp_si), 1e-300)
                if abs(ref_si - cmp_si) / scale > max(request.rel_tol, 1e-9):
                    diagnostics.append(Diagnostic(
                        "FAIL", "REFERENCE_MISMATCH",
                        f"Reference expression gives {ref_q:~P}, equation "
                        f"gives {compare_q:~P}.",
                        "One of the two formulas is wrong; check factors and exponents.",
                    ))
                base_payload["reference_value"] = {
                    "value": float(ref_q.magnitude), "unit": f"{ref_q.units:~P}"
                }

        return {
            "status": aggregate_status(diagnostics),
            **base_payload,
            "diagnostics": [d.to_dict() for d in diagnostics],
        }
    except VerifyError as exc:
        return {
            "status": exc.diagnostic.severity if exc.diagnostic.severity in {"FAIL", "ERROR"} else "ERROR",
            **base_payload,
            "diagnostics": [d.to_dict() for d in diagnostics] + [exc.diagnostic.to_dict()],
        }


def convert_quantity(value: float, from_unit: str, to_unit: str) -> dict:
    try:
        request = ConvertQuantityRequest(value=value, from_unit=from_unit, to_unit=to_unit)
    except ValidationError as exc:
        return _validation_error(exc, {
            "value": None,
            "unit": to_unit,
            "from_value": (
                value
                if isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(float(value))
                else None
            ),
            "from_unit": from_unit,
            "factor_or_offset_note": None,
        })
    try:
        converted, note = convert_quantity_value(
            request.value, request.from_unit, request.to_unit
        )
    except VerifyError as exc:
        return {
            "status": "ERROR",
            "value": None,
            "unit": request.to_unit,
            "from_value": request.value,
            "from_unit": request.from_unit,
            "factor_or_offset_note": None,
            "diagnostics": [exc.diagnostic.to_dict()],
        }
    return {
        "status": "PASS",
        "value": float(converted.magnitude),
        "unit": f"{converted.units:~P}",
        "from_value": request.value,
        "from_unit": request.from_unit,
        "factor_or_offset_note": note,
        "diagnostics": [],
    }
