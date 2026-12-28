"""Pydantic schemas for tool inputs.

Quantities stay as shorthand strings or small objects at the boundary;
strict validation happens here, dimensional validation in the engine.
"""

from __future__ import annotations

from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictFloat,
    StrictInt,
    field_validator,
    model_validator,
)


class QuantityObject(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    value: float = Field(description="Numeric magnitude in the given unit.")
    unit: str = Field(default="", description="Unit string, for example 'kohm' or 'degC'.")
    tol_pct: float | None = Field(
        default=None, ge=0, description="Symmetric tolerance in percent, >= 0."
    )
    tol_abs: float | str | None = Field(
        default=None,
        description="Symmetric absolute tolerance: a number in the same unit, "
        "or a quantity string such as '500 ohm' or '2 delta_degC'.",
    )

    @field_validator("value", "tol_pct", "tol_abs", mode="before")
    @classmethod
    def _reject_bool(cls, value):
        if isinstance(value, bool):
            raise TypeError("boolean is not a valid quantity value")
        return value


# Strict numerics so JSON true cannot coerce to 1 at the MCP layer.
QuantitySpec = str | StrictInt | StrictFloat | QuantityObject


def _reject_bool_quantities(value):
    if isinstance(value, bool):
        raise TypeError("boolean is not a valid quantity")
    if isinstance(value, dict):
        for item in value.values():
            if isinstance(item, bool):
                raise TypeError("boolean is not a valid quantity")
    return value


class SafetyFactor(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    limit: str = Field(description="Limit quantity string, for example '240 MPa'.")
    min_required: float = Field(
        gt=0, description="Minimum required safety factor, checked at nominal "
        "and at tolerance worst case."
    )
    warn_below: float | None = Field(default=None, gt=0)
    mode: Literal["upper_limit", "lower_limit"] = Field(
        default="upper_limit",
        description="upper_limit: factor = limit / result. "
        "lower_limit: factor = result / limit.",
    )


class Bounds(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    min: str | None = Field(default=None, description="Operating minimum quantity string.")
    max: str | None = Field(default=None, description="Operating maximum quantity string.")
    typical: str | None = Field(default=None, description="Typical value quantity string.")
    abs_min: str | None = Field(
        default=None, description="Absolute minimum (damage limit) quantity string."
    )
    abs_max: str | None = Field(
        default=None, description="Absolute maximum (damage limit) quantity string."
    )
    derating_factor: float | None = Field(
        default=None,
        description="Fraction of bounds.max allowed in operation, 0 < factor <= 1. "
        "Exceeding the derated limit is WARN. Not allowed on offset units (degC/degF).",
    )
    safety_factor: SafetyFactor | None = None

    @field_validator("derating_factor")
    @classmethod
    def _derating_range(cls, value: float | None) -> float | None:
        if value is not None and not (0 < value <= 1):
            raise ValueError("derating_factor must satisfy 0 < derating_factor <= 1")
        return value


class VerifyCalculationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    expression: str = Field(description="Arithmetic expression, for example 'F * L * c / I'.")
    inputs: dict[str, QuantitySpec] = Field(
        default_factory=dict,
        description="Map of variable name to quantity: a string like '10 kohm +- 5%', "
        "a bare number (dimensionless), or an object {value, unit, tol_pct, tol_abs}. "
        "Note: verify_calculation calls this 'inputs'; check_equation calls it 'variables'.",
    )
    output_unit: str | None = Field(
        default=None, description="Unit for the computed result, for example 'MPa'."
    )
    claimed_result: QuantitySpec | None = Field(
        default=None,
        description="Claimed result as a quantity string such as '0.1 MPa'. A bare "
        "number is only accepted when output_unit is also given, and is read in "
        "that unit.",
    )
    rel_tol: float = Field(default=1e-4, ge=0)
    abs_tol: float = Field(default=0.0, ge=0)
    bounds: Bounds | None = None

    @field_validator("inputs", "claimed_result", mode="before")
    @classmethod
    def _no_bools(cls, value):
        return _reject_bool_quantities(value)


class CheckEquationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    equation: str = Field(description="Equation 'LHS = RHS', for example 'V = I * R'.")
    variables: dict[str, QuantitySpec] = Field(
        default_factory=dict,
        description="Map of variable name to quantity string or object. Note: "
        "check_equation calls this 'variables'; verify_calculation calls it 'inputs'.",
    )
    solve_for: str | None = Field(
        default=None, description="Variable to solve for; may be omitted from variables."
    )
    reference_expression: str | None = Field(
        default=None,
        description="Optional independent formula for the solved value, cross-checked "
        "against the numeric solutions (passes if any root matches).",
    )
    output_unit: str | None = None
    rel_tol: float = Field(default=1e-6, ge=0)

    @field_validator("variables", mode="before")
    @classmethod
    def _no_bools(cls, value):
        return _reject_bool_quantities(value)


class ConvertQuantityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    value: float
    from_unit: str
    to_unit: str

    @field_validator("value", mode="before")
    @classmethod
    def _reject_bool(cls, value):
        if isinstance(value, bool):
            # ValueError, not TypeError: Pydantic wraps it as ValidationError.
            raise ValueError("boolean is not a valid quantity value")  # noqa: TRY004
        return value

    @model_validator(mode="after")
    def _finite(self) -> ConvertQuantityRequest:
        if self.value != self.value or abs(self.value) == float("inf"):
            raise ValueError("value must be finite")
        return self


class DiagnosticModel(BaseModel):
    severity: Literal["INFO", "WARN", "FAIL", "ERROR"]
    code: str
    message: str
    hint: str = ""
