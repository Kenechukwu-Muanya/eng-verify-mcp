"""MCP stdio server exposing the three verification tools.

Uses the official MCP Python SDK v2, where the high-level server class is
MCPServer (renamed from FastMCP in v1). Stdout is reserved for the MCP
protocol; all logging goes to stderr.
"""

from __future__ import annotations

import logging
import sys
from typing import Annotated

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from . import __version__
from .engine import check_equation as _check_equation
from .engine import convert_quantity as _convert_quantity
from .engine import verify_calculation as _verify_calculation
from .schemas import Bounds, QuantitySpec

_READ_ONLY = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)

logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
logger = logging.getLogger("eng_verify.server")


def create_server() -> MCPServer:
    server = MCPServer(
        name="eng-verify-mcp",
        version=__version__,
        instructions=(
            "Deterministic engineering and physics verification gate. "
            "Call verify_calculation before trusting any technical number: "
            "it checks dimensions, recomputes the value, evaluates tolerance "
            "corners, and enforces datasheet bounds, derating, and safety "
            "factors. Treat FAIL/ERROR as a stop sign and fix the calculation."
        ),
    )

    @server.tool(annotations=_READ_ONLY)
    def verify_calculation(
        expression: Annotated[
            str, Field(description="Arithmetic expression, for example 'F * L * c / I'.")
        ],
        inputs: Annotated[
            dict[str, QuantitySpec],
            Field(
                description="Variable name to quantity: string like "
                "'10 kohm +- 5%', bare number (dimensionless), or object "
                "{value, unit, tol_pct, tol_abs}. Named 'inputs' here; "
                "check_equation calls the same map 'variables'."
            ),
        ],
        output_unit: Annotated[
            str | None, Field(description="Unit for the computed result, e.g. 'MPa'.")
        ] = None,
        claimed_result: Annotated[
            QuantitySpec | None,
            Field(
                description="Claimed result as a quantity string such as "
                "'0.1 MPa'. A bare number is only accepted with output_unit "
                "set, and is read in that unit."
            ),
        ] = None,
        rel_tol: float = 1e-4,
        abs_tol: float = 0.0,
        bounds: Annotated[
            Bounds | None,
            Field(
                description="Datasheet bounds: min/max/typical/abs_min/"
                "abs_max quantity strings, derating_factor, safety_factor."
            ),
        ] = None,
    ) -> dict:
        """Verify an engineering calculation deterministically.

        expression uses + - * / ** (or ^) and whitelisted functions (sin, cos, sqrt,
        exp, log, abs, min, max, ...). inputs map names to quantity strings
        like "45 degC" or "10 kohm +- 5%", or objects {value, unit, tol_pct}.
        Note the parameter name: this tool takes "inputs";
        check_equation takes the same map as "variables".
        bounds may carry min/max/typical/abs_min/abs_max quantity strings,
        derating_factor, and safety_factor {limit, min_required, warn_below,
        mode}. Returns status PASS/WARN/FAIL/ERROR, computed value with
        tolerance worst case, bounds and claim checks, and diagnostics with
        machine-readable codes and remediation hints.
        """
        return _verify_calculation(
            expression=expression,
            inputs=dict(inputs),
            output_unit=output_unit,
            claimed_result=claimed_result,
            rel_tol=rel_tol,
            abs_tol=abs_tol,
            bounds=bounds,
        )

    @server.tool(annotations=_READ_ONLY)
    def check_equation(
        equation: Annotated[
            str, Field(description="Equation 'LHS = RHS', for example 'V = I * R'.")
        ],
        variables: Annotated[
            dict[str, QuantitySpec],
            Field(
                description="Variable name to quantity string or object. "
                "Named 'variables' here; verify_calculation calls the "
                "same map 'inputs'."
            ),
        ],
        solve_for: Annotated[
            str | None,
            Field(description="Variable to solve for; may be omitted from variables."),
        ] = None,
        reference_expression: Annotated[
            str | None,
            Field(
                description="Optional independent formula for the solved "
                "value, cross-checked against the numeric solutions "
                "(passes if any root matches)."
            ),
        ] = None,
        output_unit: str | None = None,
        rel_tol: float = 1e-6,
    ) -> dict:
        """Check an equation for dimensional consistency and optionally solve it.

        equation is "LHS = RHS". variables map names to quantity strings.
        Note the parameter name: this tool takes "variables";
        verify_calculation takes the same map as "inputs".
        With solve_for, returns symbolic and numeric solutions; the unknown
        may be omitted from variables and its required dimension is derived.
        reference_expression, if given, is cross-checked against the result.
        """
        return _check_equation(
            equation=equation,
            variables=dict(variables),
            solve_for=solve_for,
            reference_expression=reference_expression,
            output_unit=output_unit,
            rel_tol=rel_tol,
        )

    @server.tool(annotations=_READ_ONLY)
    def convert_quantity(value: float, from_unit: str, to_unit: str) -> dict:
        """Convert a quantity between units, with explicit offset handling.

        Temperature conversions (degC/degF/K) report the offset explicitly
        instead of pretending a scale factor applies.
        """
        return _convert_quantity(value=value, from_unit=from_unit, to_unit=to_unit)

    return server


def main() -> None:
    logger.info("eng-verify-mcp %s starting on stdio", __version__)
    create_server().run(transport="stdio")


if __name__ == "__main__":
    main()
