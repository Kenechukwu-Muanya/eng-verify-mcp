"""Unit registry, quantity parsing, and offset-temperature rules.

Offset temperatures (degC, degF) are absolute temperatures, not deltas.
Pint is configured with autoconvert_offset_to_baseunit=False so that
degC - degC yields a delta and ambiguous offset arithmetic raises instead
of silently producing a wrong number. On top of Pint we add the coupled
case agents actually hit: an absolute temperature plus a temperature
difference expressed in kelvin, e.g. 45 degC + 18 W * 6.2 K/W.
"""

from __future__ import annotations

import math
import re
import tokenize
from dataclasses import dataclass

import pint
from pint.errors import DimensionalityError, OffsetUnitCalculusError, UndefinedUnitError

from .errors import VerifyError

ureg = pint.UnitRegistry(autoconvert_offset_to_baseunit=False)
Q_ = ureg.Quantity

OFFSET_UNITS = {"degree_Celsius", "degree_Fahrenheit"}

_GAUGE_RE = re.compile(r"\b(psig|barg|psid|inHg_gauge)\b", re.IGNORECASE)

_UNICODE_MAP = [
    ("°C", "degC"),
    ("°F", "degF"),
    ("℃", "degC"),
    ("℉", "degF"),
    ("Ω", "ohm"),
    ("Ω", "ohm"),
    ("µ", "u"),
    ("μ", "u"),
    ("±", "+-"),
    ("·", "*"),
    ("×", "*"),
    ("−", "-"),
]


def normalise_text(text: str) -> str:
    out = text
    for src, dst in _UNICODE_MAP:
        out = out.replace(src, dst)
    # Ohm spellings Pint does not define: kOhm, MOhm, mOhm, uOhm, GOhm.
    out = re.sub(r"\bkOhm\b", "kohm", out)
    out = re.sub(r"\bMOhm\b", "Mohm", out)
    out = re.sub(r"\bmOhm\b", "milliohm", out)
    out = re.sub(r"\buOhm\b", "microohm", out)
    out = re.sub(r"\bGOhm\b", "gigaohm", out)
    out = re.sub(r"\bOhm\b", "ohm", out)
    out = re.sub(r"\bohms\b", "ohm", out)
    return out


def reject_gauge_pressure(text: str) -> None:
    if _GAUGE_RE.search(text):
        raise VerifyError(
            "GAUGE_PRESSURE_UNSUPPORTED",
            f"Gauge pressure units are not supported in v0.1: {text!r}.",
            "Convert to absolute pressure (for example kPa absolute, adding local "
            "atmospheric pressure) or express it as a pressure difference in Pa/kPa.",
        )


def parse_unit(unit_text: str):
    """Parse a unit string into a Pint Unit, with a clear diagnostic on failure."""
    text = normalise_text(str(unit_text)).strip()
    if not text or text in {"1", "dimensionless", "-"}:
        return ureg.dimensionless
    reject_gauge_pressure(text)
    try:
        return ureg.Unit(text)
    except (
        UndefinedUnitError,
        pint.errors.DefinitionSyntaxError,
        ValueError,
        ZeroDivisionError,
        OverflowError,
        SyntaxError,
        tokenize.TokenError,
    ) as exc:
        raise VerifyError(
            "UNKNOWN_UNIT",
            f"Unknown or unparseable unit: {unit_text!r}.",
            "Use Pint unit names such as 'MPa', 'kohm', 'degC', 'delta_degC', "
            "'K/W', 'rpm', 'L/min'.",
        ) from exc


_NUMBER_RE = re.compile(
    r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*(.*?)\s*$"
)
_TOL_RE = re.compile(r"^(.*?)\s*(?:\+-|\+\/-)\s*(.+?)\s*$")


@dataclass
class ParsedQuantity:
    quantity: object  # pint Quantity
    tol_abs: float = 0.0  # absolute tolerance in the quantity's own unit

    @property
    def has_tolerance(self) -> bool:
        return self.tol_abs > 0


def _quantity_from_value_unit(value: float, unit_text: str):
    unit = parse_unit(unit_text) if unit_text else ureg.dimensionless
    return Q_(value, unit)


def _tolerance_magnitude(tol_q, quantity, raw) -> float:
    if float(tol_q.magnitude) < 0:
        raise VerifyError(
            "INVALID_QUANTITY",
            f"Tolerance must not be negative: {raw!r}.",
            "Give the tolerance as a positive magnitude, for example '+- 5%'.",
        )
    if str(tol_q.units) == "dimensionless":
        # A bare tolerance number inherits the quantity's unit, matching
        # the object form {"tol_abs": 0.5}.
        return abs(float(tol_q.magnitude))
    if "percent" in unit_names(tol_q) and str(quantity.dimensionality) != "dimensionless":
        # Spelled-out percent is equivalent to "%": a relative tolerance.
        return abs(float(quantity.magnitude)) * abs(
            float(tol_q.to(ureg.dimensionless).magnitude)
        )
    if str(tol_q.dimensionality) == "dimensionless":
        if str(quantity.dimensionality) == "dimensionless":
            return abs(float(tol_q.to(quantity.units).magnitude))
        raise VerifyError(
            "TOLERANCE_UNIT_MISMATCH",
            f"Tolerance {raw!r} does not match the quantity unit.",
            "Give the tolerance in the quantity's unit, or as a percent "
            "such as '+- 5%'.",
        )
    if is_absolute_temperature(quantity):
        if is_absolute_temperature(tol_q):
            raise VerifyError(
                "TOLERANCE_UNIT_MISMATCH",
                f"Tolerance {raw!r} is an absolute temperature, not a difference.",
                "Express the tolerance as a difference, for example '2 delta_degC' "
                "or '2 K'.",
            )
        try:
            return abs(float(tol_q.to(_offset_delta_unit(quantity)).magnitude))
        except (DimensionalityError, OffsetUnitCalculusError) as exc:
            raise VerifyError(
                "TOLERANCE_UNIT_MISMATCH",
                f"Tolerance {raw!r} does not match the quantity unit.",
            ) from exc
    if has_offset_unit(tol_q):
        raise VerifyError(
            "TOLERANCE_UNIT_MISMATCH",
            f"Tolerance {raw!r} is an absolute temperature, not a difference.",
            "Express the tolerance as a difference, for example '2 delta_degC'.",
        )
    try:
        return abs(float(tol_q.to(quantity.units).magnitude))
    except (DimensionalityError, OffsetUnitCalculusError) as exc:
        raise VerifyError(
            "TOLERANCE_UNIT_MISMATCH",
            f"Tolerance {raw!r} does not match the quantity unit.",
        ) from exc


def parse_quantity(spec) -> ParsedQuantity:
    """Parse a quantity shorthand string, number, or object into a quantity.

    Accepted:
      "45 degC", "10 kOhm +- 5%", "3.3 kohm +/- 0.1 kohm", "12 V", "2"
      12.5  (dimensionless)
      {"value": 10, "unit": "kohm", "tol_pct": 5}
      {"value": 10, "unit": "kohm", "tol_abs": 0.5}  (same unit)
      {"value": 10, "unit": "kohm", "tol_abs": "500 ohm"}
    """
    if isinstance(spec, (int, float)) and not isinstance(spec, bool):
        if not math.isfinite(float(spec)):
            raise VerifyError("NON_FINITE_VALUE", f"Value is not finite: {spec!r}.")
        return ParsedQuantity(Q_(float(spec), ureg.dimensionless))

    if hasattr(spec, "model_dump") and not isinstance(spec, dict):
        spec = spec.model_dump()

    if isinstance(spec, dict):
        if "value" not in spec:
            raise VerifyError(
                "INVALID_QUANTITY",
                f"Quantity object needs a 'value' field: {spec!r}.",
                "Use {\"value\": 10, \"unit\": \"kohm\", \"tol_pct\": 5}.",
            )
        if isinstance(spec["value"], bool):
            raise VerifyError("INVALID_QUANTITY", "Boolean is not a valid quantity value.")
        try:
            value = float(spec["value"])
        except (TypeError, ValueError) as exc:
            raise VerifyError(
                "INVALID_QUANTITY", f"Quantity value is not a number: {spec['value']!r}."
            ) from exc
        if not math.isfinite(value):
            raise VerifyError("NON_FINITE_VALUE", f"Value is not finite: {value!r}.")
        quantity = _quantity_from_value_unit(value, str(spec.get("unit", "")))
        tol_abs = 0.0
        if spec.get("tol_pct") is not None:
            if isinstance(spec["tol_pct"], bool):
                raise VerifyError("INVALID_QUANTITY", "Boolean is not a valid tolerance.")
            try:
                tol_pct = float(spec["tol_pct"])
            except (TypeError, ValueError) as exc:
                raise VerifyError(
                    "INVALID_QUANTITY", f"tol_pct is not a number: {spec['tol_pct']!r}."
                ) from exc
            if not math.isfinite(tol_pct) or tol_pct < 0:
                raise VerifyError(
                    "INVALID_QUANTITY",
                    f"Tolerance must be a finite, non-negative percent: {tol_pct!r}.",
                )
            tol_abs += abs(value) * tol_pct / 100.0
        if spec.get("tol_abs") is not None:
            raw = spec["tol_abs"]
            if isinstance(raw, bool):
                raise VerifyError("INVALID_QUANTITY", "Boolean is not a valid tolerance.")
            if isinstance(raw, (int, float)):
                if not math.isfinite(float(raw)) or float(raw) < 0:
                    raise VerifyError(
                        "INVALID_QUANTITY",
                        f"Tolerance must be finite and non-negative: {raw!r}.",
                    )
                tol_abs += float(raw)
            else:
                tol_q = parse_quantity(str(raw)).quantity
                tol_abs += _tolerance_magnitude(tol_q, quantity, raw)
        return ParsedQuantity(quantity, tol_abs)

    if isinstance(spec, str):
        text = normalise_text(spec).strip()
        reject_gauge_pressure(text)
        tol_abs = 0.0
        tol_match = _TOL_RE.match(text)
        main_text = text
        tol_text = None
        if tol_match and "+-" in text or (tol_match and "+/-" in text):
            main_text, tol_text = tol_match.group(1), tol_match.group(2)
        match = _NUMBER_RE.match(main_text)
        if not match:
            raise VerifyError(
                "INVALID_QUANTITY",
                f"Could not parse quantity: {spec!r}.",
                "Use forms like '45 degC', '10 kohm +- 5%', '12 V'.",
            )
        value = float(match.group(1))
        if not math.isfinite(value):
            raise VerifyError("NON_FINITE_VALUE", f"Value is not finite: {spec!r}.")
        unit_text = match.group(2).strip()
        quantity = _quantity_from_value_unit(value, unit_text)
        if tol_text is not None:
            tol_text = tol_text.strip()
            if tol_text.endswith("%"):
                try:
                    tol_pct = float(tol_text[:-1].strip())
                except ValueError as exc:
                    raise VerifyError(
                        "INVALID_QUANTITY",
                        f"Could not parse percent tolerance in {spec!r}.",
                        "Use forms like '10 kohm +- 5%'.",
                    ) from exc
                if not math.isfinite(tol_pct) or tol_pct < 0:
                    raise VerifyError(
                        "INVALID_QUANTITY",
                        f"Tolerance must be a finite, non-negative percent: {spec!r}.",
                    )
                tol_abs = abs(value) * tol_pct / 100.0
            else:
                tol_q = parse_quantity(tol_text).quantity
                tol_abs = _tolerance_magnitude(tol_q, quantity, tol_text)
        return ParsedQuantity(quantity, tol_abs)

    raise VerifyError(
        "INVALID_QUANTITY",
        f"Unsupported quantity specification: {spec!r}.",
        "Use a string like '45 degC' or an object {value, unit, tol_pct}.",
    )


def unit_names(quantity) -> set[str]:
    try:
        return {name for name, _ in quantity.units._units.items()}
    except AttributeError:
        return set()


def has_offset_unit(quantity) -> bool:
    return bool(unit_names(quantity) & OFFSET_UNITS)


def is_absolute_temperature(quantity) -> bool:
    return has_offset_unit(quantity) and str(quantity.dimensionality) == "[temperature]"


DELTA_UNITS = {"delta_degree_Celsius", "delta_degree_Fahrenheit"}


def is_temperature_delta(quantity) -> bool:
    # Bare kelvin is an absolute temperature; only delta units, or a kelvin
    # quantity derived from a product/quotient (marked by the evaluator),
    # count as a temperature difference.
    if str(quantity.dimensionality) != "[temperature]":
        return False
    if unit_names(quantity) & DELTA_UNITS:
        return True
    return bool(getattr(quantity, "_eng_temperature_delta", False))


def mark_temperature_delta(quantity):
    if str(quantity.dimensionality) == "[temperature]" and not has_offset_unit(quantity):
        quantity._eng_temperature_delta = True
    return quantity


def is_kelvin_absolute(quantity) -> bool:
    return (
        str(quantity.dimensionality) == "[temperature]"
        and not is_absolute_temperature(quantity)
        and not is_temperature_delta(quantity)
    )


def dimensionality_str(quantity) -> str:
    dim = str(quantity.dimensionality)
    return "dimensionless" if dim == "dimensionless" else dim


def _offset_delta_unit(quantity):
    names = unit_names(quantity)
    if "degree_Fahrenheit" in names:
        return ureg.delta_degF
    return ureg.delta_degC


def add_quantities(left, right, subtract: bool = False):
    """Add/subtract with explicit offset-temperature semantics."""
    left_abs = is_absolute_temperature(left)
    right_abs = is_absolute_temperature(right)
    left_kelvin_abs = is_kelvin_absolute(left)
    right_kelvin_abs = is_kelvin_absolute(right)
    left_delta = is_temperature_delta(left)
    right_delta = is_temperature_delta(right)
    op = "-" if subtract else "+"

    if (left_abs or left_kelvin_abs) and (right_abs or right_kelvin_abs):
        if subtract:
            diff = float(left.to(ureg.kelvin).magnitude) - float(
                right.to(ureg.kelvin).magnitude
            )
            return Q_(diff, ureg.delta_degC)
        if left_kelvin_abs and right_kelvin_abs:
            # Kelvin is a ratio scale, so K + K is valid algebra (film
            # temperature, linearised radiation); the sum stays absolute.
            total = float(left.to(ureg.kelvin).magnitude) + float(
                right.to(ureg.kelvin).magnitude
            )
            return Q_(total, ureg.kelvin)
        raise VerifyError(
            "OFFSET_UNIT_ADDITION_ERROR",
            "Cannot add an offset temperature to an absolute temperature "
            f"({left:~P} + {right:~P}).",
            "Add a temperature difference instead, for example '10 delta_degC' "
            "or a computed delta such as P * R_th in kelvin. Kelvin plus "
            "kelvin is allowed; degC/degF plus an absolute temperature is not.",
        )
    if left_abs and right_delta:
        delta = right.to(_offset_delta_unit(left))
        return left - delta if subtract else left + delta
    if right_abs and left_delta:
        if subtract:
            raise VerifyError(
                "OFFSET_UNIT_ADDITION_ERROR",
                "Cannot subtract an absolute temperature from a temperature "
                f"difference ({left:~P} - {right:~P}).",
                "Subtract absolute from absolute to get a delta, or convert "
                "the absolute temperature to kelvin first.",
            )
        delta = left.to(_offset_delta_unit(right))
        return right + delta
    if left_kelvin_abs and right_delta:
        # Absolute kelvin plus/minus a difference is still absolute.
        delta_k = float(right.to(ureg.delta_degC).magnitude)
        value = float(left.to(ureg.kelvin).magnitude)
        return Q_(value - delta_k if subtract else value + delta_k, ureg.kelvin)
    if right_kelvin_abs and left_delta:
        if subtract:
            raise VerifyError(
                "OFFSET_UNIT_ADDITION_ERROR",
                "Cannot subtract an absolute temperature from a temperature "
                f"difference ({left:~P} - {right:~P}).",
                "Subtract absolute from absolute to get a delta, or convert "
                "the absolute temperature to kelvin first.",
            )
        delta_k = float(left.to(ureg.delta_degC).magnitude)
        return Q_(float(right.to(ureg.kelvin).magnitude) + delta_k, ureg.kelvin)
    if left_delta and right_delta:
        left_d = float(left.to(ureg.delta_degC).magnitude)
        right_d = float(right.to(ureg.delta_degC).magnitude)
        return Q_(left_d - right_d if subtract else left_d + right_d, ureg.delta_degC)
    if left_abs or right_abs:
        # One side is an absolute temperature, the other is not a temperature
        # at all: a plain dimensional mismatch.
        raise VerifyError(
            "DIMENSIONAL_MISMATCH",
            f"Cannot compute {left:~P} {op} {right:~P}: incompatible dimensions "
            f"({dimensionality_str(left)} vs {dimensionality_str(right)}).",
            "Check that both sides of + and - carry the same dimensions.",
        )
    try:
        return left - right if subtract else left + right
    except DimensionalityError as exc:
        raise VerifyError(
            "DIMENSIONAL_MISMATCH",
            f"Cannot compute {left:~P} {op} {right:~P}: incompatible dimensions "
            f"({dimensionality_str(left)} vs {dimensionality_str(right)}).",
            "Check that both sides of + and - carry the same dimensions. "
            "A missing factor (for example t instead of t**2) is a common cause.",
        ) from exc
    except OffsetUnitCalculusError as exc:
        raise VerifyError(
            "OFFSET_UNIT_ADDITION_ERROR",
            f"Ambiguous offset-unit arithmetic: {left:~P} {op} {right:~P}.",
            "Use delta_degC for differences or convert absolute temperatures "
            "to kelvin before combining them.",
        ) from exc


def reject_offset_nonlinear(quantity, context: str) -> None:
    if has_offset_unit(quantity):
        raise VerifyError(
            "OFFSET_UNIT_IN_NONLINEAR_OP",
            f"Absolute temperature {quantity:~P} used in {context}. "
            "Offset units (degC/degF) cannot be multiplied, divided, or "
            "raised to a power.",
            "Convert to kelvin first (for example 25 degC = 298.15 K) before "
            "using it in products, quotients, or powers such as T**4.",
        )


def convert_quantity_value(value: float, from_unit: str, to_unit: str):
    """Convert and return (quantity, note). Offset conversions are explicit."""
    src = _quantity_from_value_unit(float(value), from_unit)
    target = parse_unit(to_unit)
    try:
        converted = src.to(target)
    except (DimensionalityError, OffsetUnitCalculusError) as exc:
        raise VerifyError(
            "UNIT_CONVERSION_MISMATCH",
            f"Cannot convert {from_unit!r} to {to_unit!r}: incompatible dimensions "
            f"({dimensionality_str(src)} vs {dimensionality_str(Q_(1, target))}).",
            "Check the two units measure the same physical quantity.",
        ) from exc
    if has_offset_unit(src) or has_offset_unit(converted):
        note = (
            "Offset temperature conversion: the zero points differ "
            "(0 degC = 273.15 K, 0 degF = 255.372 K), so this is a shift, "
            "not a scale factor. Temperature differences use delta_degC/"
            "delta_degF and scale without offset."
        )
    elif str(src.dimensionality) == "dimensionless" and str(
        converted.dimensionality
    ) == "dimensionless":
        factor = float(Q_(1, src.units).to(target).magnitude)
        note = f"Scale factor: 1 {from_unit} = {factor:g} {to_unit}."
    else:
        factor = float(Q_(1, src.units).to(target).magnitude)
        note = f"Scale factor: 1 {from_unit} = {factor:g} {to_unit}."
    return converted, note
