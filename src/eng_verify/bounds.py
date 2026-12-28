"""Bounds, derating, and safety-factor semantics.

Rules (status aggregation is ERROR > FAIL > WARN > PASS):
- FAIL: absolute bounds breached by nominal or any tolerance corner,
  operating bounds breached by nominal, safety factor below min_required
  at nominal or at the tolerance worst case.
- WARN: derated limit exceeded, tolerance corner breaching operating
  bounds, safety factor below warn_below.
Margins and utilization are always reported when a max bound exists so an
agent can see how close the design sits to the limit, not just pass/fail.
"""

from __future__ import annotations

from pint.errors import DimensionalityError, OffsetUnitCalculusError

from .errors import Diagnostic, VerifyError
from .schemas import Bounds
from .units import Q_, has_offset_unit, parse_quantity


def _bound_value(spec: str | None, display_unit, label: str) -> float | None:
    if spec is None:
        return None
    quantity = parse_quantity(spec).quantity
    try:
        return float(quantity.to(display_unit).magnitude)
    except (DimensionalityError, OffsetUnitCalculusError) as exc:
        raise VerifyError(
            "BOUNDS_UNIT_MISMATCH",
            f"Bound {label}={spec!r} is incompatible with the computed unit.",
            "Express bounds in a unit with the same dimensions as the result.",
        ) from exc


def check_bounds(
    nominal: float,
    worst_min: float,
    worst_max: float,
    display_unit,
    unit_label: str,
    bounds: Bounds,
    diagnostics: list[Diagnostic],
) -> dict:
    result: dict = {"unit": unit_label}

    op_min = _bound_value(bounds.min, display_unit, "min")
    op_max = _bound_value(bounds.max, display_unit, "max")
    typical = _bound_value(bounds.typical, display_unit, "typical")
    abs_min = _bound_value(bounds.abs_min, display_unit, "abs_min")
    abs_max = _bound_value(bounds.abs_max, display_unit, "abs_max")

    for label, value in [
        ("min", op_min), ("max", op_max), ("typical", typical),
        ("abs_min", abs_min), ("abs_max", abs_max),
    ]:
        if value is not None:
            result[label] = value

    offset_display = has_offset_unit(Q_(1, display_unit))
    if op_max is not None:
        result["margin_to_max"] = op_max - nominal
        result["worst_case_margin_to_max"] = op_max - worst_max
        # Utilization is a ratio; on offset scales (degC/degF) it depends
        # on the arbitrary zero, so it is omitted rather than misleading.
        if op_max != 0 and not offset_display:
            result["utilization_pct"] = nominal / op_max * 100.0
            result["worst_case_utilization_pct"] = worst_max / op_max * 100.0
    if op_min is not None:
        result["margin_to_min"] = nominal - op_min
        result["worst_case_margin_to_min"] = worst_min - op_min
    if typical is not None:
        result["margin_to_typical"] = nominal - typical

    def fmt(value: float) -> str:
        return f"{value:g} {unit_label}".strip()

    if abs_max is not None:
        result["abs_max_margin"] = abs_max - worst_max
    if abs_min is not None:
        result["abs_min_margin"] = worst_min - abs_min

    # Absolute bounds: nominal or corner breach is a hard FAIL.
    if abs_max is not None and worst_max > abs_max:
        which = "nominal" if nominal > abs_max else "worst-case corner"
        diagnostics.append(Diagnostic(
            "FAIL", "ABS_MAX_EXCEEDED",
            f"Result {fmt(worst_max)} ({which}) exceeds absolute maximum "
            f"{fmt(abs_max)}.",
            "Absolute maximum ratings are damage limits, not operating "
            "targets. Reduce the stress or choose a higher-rated part.",
        ))
    if abs_min is not None and worst_min < abs_min:
        which = "nominal" if nominal < abs_min else "worst-case corner"
        diagnostics.append(Diagnostic(
            "FAIL", "ABS_MIN_EXCEEDED",
            f"Result {fmt(worst_min)} ({which}) is below absolute minimum "
            f"{fmt(abs_min)}.",
            "Absolute minimum ratings are damage limits. Raise the value or "
            "choose a differently rated part.",
        ))

    # Operating bounds: nominal breach FAIL, corner breach WARN.
    if op_max is not None:
        if nominal > op_max and not (abs_max is not None and nominal > abs_max):
            diagnostics.append(Diagnostic(
                "FAIL", "OPERATING_MAX_EXCEEDED",
                f"Nominal result {fmt(nominal)} exceeds operating maximum "
                f"{fmt(op_max)}.",
                "Reduce the nominal stress or select a part with a higher "
                "operating limit.",
            ))
        elif (
            worst_max > op_max
            and nominal <= op_max
            and not (abs_max is not None and worst_max > abs_max)
        ):
            diagnostics.append(Diagnostic(
                "WARN", "TOLERANCE_CORNER_BREACH",
                f"Nominal {fmt(nominal)} is within the operating maximum "
                f"{fmt(op_max)}, but the tolerance worst case "
                f"{fmt(worst_max)} breaches it.",
                "Tighten component tolerances, add margin, or pick a "
                "higher-rated part so corners stay in bounds.",
            ))
    if op_min is not None:
        if nominal < op_min and not (abs_min is not None and nominal < abs_min):
            diagnostics.append(Diagnostic(
                "FAIL", "OPERATING_MIN_EXCEEDED",
                f"Nominal result {fmt(nominal)} is below operating minimum "
                f"{fmt(op_min)}.",
                "Raise the nominal value or select a part with a lower "
                "operating minimum.",
            ))
        elif (
            worst_min < op_min
            and nominal >= op_min
            and not (abs_min is not None and worst_min < abs_min)
        ):
            diagnostics.append(Diagnostic(
                "WARN", "TOLERANCE_CORNER_BREACH",
                f"Nominal {fmt(nominal)} is within the operating minimum "
                f"{fmt(op_min)}, but the tolerance worst case "
                f"{fmt(worst_min)} breaches it.",
                "Tighten component tolerances or add margin so corners "
                "stay in bounds.",
            ))

    if bounds.derating_factor is not None:
        if offset_display:
            raise VerifyError(
                "DERATING_OFFSET_UNIT",
                "Derating factor cannot be applied to an offset temperature "
                f"({unit_label}); the result depends on the arbitrary zero "
                "of the scale.",
                "Derate the temperature rise instead: express the result "
                "and bound as delta_degC above ambient, or in kelvin.",
            )
        result["derating_factor"] = bounds.derating_factor
        if op_max is None:
            diagnostics.append(Diagnostic(
                "WARN", "DERATING_WITHOUT_MAX",
                "derating_factor was supplied without a max bound, so no "
                "derated limit could be checked.",
                "Supply bounds.max (the rated limit) alongside derating_factor.",
            ))
        else:
            derated = op_max * bounds.derating_factor
            result["derated_limit"] = derated
            result["margin_to_derated_limit"] = derated - nominal
            if nominal > derated and nominal <= op_max:
                diagnostics.append(Diagnostic(
                    "WARN", "DERATING_EXCEEDED",
                    f"Nominal result {fmt(nominal)} exceeds the derated limit "
                    f"{fmt(derated)} ({bounds.derating_factor:g} x rated "
                    f"{fmt(op_max)}), while staying under the rating itself.",
                    "Use a higher-rated part or reduce stress to restore the "
                    "derating margin your reliability policy requires.",
                ))
            elif worst_max > derated and nominal <= derated:
                diagnostics.append(Diagnostic(
                    "WARN", "DERATING_EXCEEDED",
                    f"Tolerance worst case {fmt(worst_max)} exceeds the "
                    f"derated limit {fmt(derated)}.",
                    "Tighten tolerances or use a higher-rated part.",
                ))

    if bounds.safety_factor is not None:
        if offset_display:
            raise VerifyError(
                "SAFETY_FACTOR_INVALID",
                "Safety factor cannot be applied to an offset temperature "
                f"({unit_label}); the ratio depends on the arbitrary zero "
                "of the scale.",
                "Apply the safety factor to the temperature rise instead: "
                "express the result and limit as delta_degC above ambient, "
                "or in kelvin.",
            )
        sf = bounds.safety_factor
        limit = _bound_value(sf.limit, display_unit, "safety_factor.limit")
        if limit is None or limit <= 0 or nominal < 0 or worst_min < 0:
            raise VerifyError(
                "SAFETY_FACTOR_INVALID",
                "Safety factor needs a positive limit and a non-negative "
                f"result; got limit {fmt(limit) if limit is not None else None}, "
                f"nominal {fmt(nominal)}, worst case {fmt(worst_min)} "
                f"to {fmt(worst_max)}.",
                "Check the sign convention: give the limit and the applied "
                "stress/capacity as positive magnitudes.",
            )
        if sf.mode == "upper_limit":
            actual = limit / nominal if nominal > 0 else None
            worst = limit / worst_max if worst_max > 0 else None
        else:
            actual = nominal / limit
            worst = worst_min / limit
        result["safety_factor"] = {
            "limit": limit,
            "mode": sf.mode,
            "min_required": sf.min_required,
            "warn_below": sf.warn_below,
            "actual_safety_factor": actual,
            "worst_case_safety_factor": worst,
        }
        result["actual_safety_factor"] = actual
        result["worst_case_safety_factor"] = worst
        if actual is None and worst is None:
            diagnostics.append(Diagnostic(
                "INFO", "SAFETY_FACTOR_UNBOUNDED",
                "Nominal and worst-case results are zero, so the safety "
                f"factor against limit {fmt(limit)} is unbounded.",
                "No action needed; a zero applied stress cannot breach "
                "the limit.",
            ))
        elif (actual is not None and actual < sf.min_required) or (
            worst is not None and worst < sf.min_required
        ):
            which = (
                "nominal"
                if actual is not None and actual < sf.min_required
                else "tolerance worst case"
            )
            shown = actual if which == "nominal" else worst
            diagnostics.append(Diagnostic(
                "FAIL", "SAFETY_FACTOR_FAIL",
                f"Safety factor at the {which} is {shown:.3g}, below the "
                f"required minimum {sf.min_required:g} (limit "
                f"{fmt(limit)}, nominal {fmt(nominal)}, worst case "
                f"{fmt(worst_min)} to {fmt(worst_max)}, mode {sf.mode}). "
                "A minimum required safety factor must hold at the "
                "tolerance worst case, not only at nominal.",
                "Increase the limit (stronger part/material), reduce the "
                "applied stress, or tighten tolerances until the "
                "worst-case factor clears the requirement.",
            ))
        elif sf.warn_below is not None and (
            (actual is not None and actual < sf.warn_below)
            or (worst is not None and worst < sf.warn_below)
        ):
            shown = worst if worst is not None else actual
            diagnostics.append(Diagnostic(
                "WARN", "SAFETY_FACTOR_LOW",
                f"Safety factor {shown:.3g} passes the minimum "
                f"{sf.min_required:g} but is below the warning threshold "
                f"{sf.warn_below:g}.",
                "Consider adding margin; tolerance corners erode this factor.",
            ))

    return result
