"""Command line interface: eng-verify check | solve | convert.

JSON goes to stdout; human diagnostics stay inside the JSON payload.
Exit codes: 0 PASS/WARN, 1 FAIL, 2 ERROR or usage problems.
"""

from __future__ import annotations

import argparse
import json
import sys

from .engine import check_equation, convert_quantity, verify_calculation


def _exit_code(payload: dict) -> int:
    status = payload.get("status")
    if status == "FAIL":
        return 1
    if status == "ERROR":
        return 2
    return 0


def _emit(payload: dict) -> int:
    try:
        text = json.dumps(payload, indent=2, allow_nan=False)
    except ValueError:
        payload = _cli_error("Result contained a non-finite number.")
        text = json.dumps(payload, indent=2, allow_nan=False)
    sys.stdout.write(text + "\n")
    return _exit_code(payload)


def _cli_error(message: str) -> dict:
    return {
        "status": "ERROR",
        "diagnostics": [{
            "severity": "ERROR",
            "code": "INVALID_REQUEST",
            "message": message,
            "hint": "Check the JSON payload keys and types against the tool schema.",
        }],
    }


class _CliUsageError(Exception):
    pass


def _parse_assignments(items: list[str] | None, flag: str) -> dict:
    result = {}
    for item in items or []:
        if "=" not in item:
            raise _CliUsageError(f"{flag} expects NAME=QUANTITY, got {item!r}")
        name, value = item.split("=", 1)
        result[name.strip()] = value.strip()
    return result


_JSON_KEYS = {
    "check": (
        {"expression", "inputs", "output_unit", "claimed_result",
         "rel_tol", "abs_tol", "bounds"},
        {"expression"},
    ),
    "solve": (
        {"equation", "variables", "solve_for", "reference_expression",
         "output_unit", "rel_tol"},
        {"equation"},
    ),
    "convert": ({"value", "from_unit", "to_unit"}, {"value", "from_unit", "to_unit"}),
}


def _load_json_arg(raw: str, command: str) -> dict:
    try:
        if raw == "-":
            payload = json.load(sys.stdin)
        else:
            with open(raw, encoding="utf-8") as handle:
                payload = json.load(handle)
    except (json.JSONDecodeError, OSError, UnicodeDecodeError) as exc:
        raise _CliUsageError(f"Could not read JSON payload: {exc}") from exc
    if not isinstance(payload, dict):
        raise _CliUsageError("JSON payload must be an object.")
    allowed, required = _JSON_KEYS[command]
    unknown = set(payload) - allowed
    if unknown:
        raise _CliUsageError(
            f"Unknown JSON keys for {command}: {', '.join(sorted(unknown))}."
        )
    missing = required - set(payload)
    if missing:
        raise _CliUsageError(
            f"Missing JSON keys for {command}: {', '.join(sorted(missing))}."
        )
    return payload


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="eng-verify",
        description="Deterministic engineering and physics verifier.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="Verify a calculation (verify_calculation).")
    check.add_argument("--expression", help="e.g. 'F*L*c/I'")
    check.add_argument(
        "--input", action="append", dest="inputs", metavar="NAME=QUANTITY",
        help="Repeatable, e.g. --input F='500 N' --input L='600 mm'",
    )
    check.add_argument("--output-unit")
    check.add_argument("--claimed", help="Claimed result, e.g. '0.1 MPa'")
    check.add_argument("--rel-tol", type=float, default=1e-4)
    check.add_argument("--abs-tol", type=float, default=0.0)
    check.add_argument("--bounds-json", help="Bounds as a JSON string.")
    check.add_argument(
        "--json", dest="json_payload",
        help="Read the full request JSON from a file, or '-' for stdin.",
    )

    solve = sub.add_parser("solve", help="Check/solve an equation (check_equation).")
    solve.add_argument("--equation", help="e.g. 'V_drop = 2*I*rho*L/A'")
    solve.add_argument(
        "--var", action="append", dest="variables", metavar="NAME=QUANTITY",
        help="Repeatable, e.g. --var I='10 A'",
    )
    solve.add_argument("--solve-for")
    solve.add_argument("--reference-expression")
    solve.add_argument("--output-unit")
    solve.add_argument(
        "--json", dest="json_payload",
        help="Read the full request JSON from a file, or '-' for stdin.",
    )

    convert = sub.add_parser("convert", help="Convert units (convert_quantity).")
    convert.add_argument("value", type=float, nargs="?")
    convert.add_argument("from_unit", nargs="?")
    convert.add_argument("to_unit", nargs="?")
    convert.add_argument(
        "--json", dest="json_payload",
        help="Read the full request JSON from a file, or '-' for stdin.",
    )
    return parser


def _main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "check":
        if args.json_payload:
            payload = verify_calculation(**_load_json_arg(args.json_payload, "check"))
        else:
            if not args.expression:
                parser.error("check needs --expression or --json")
            bounds = None
            if args.bounds_json:
                try:
                    bounds = json.loads(args.bounds_json)
                except json.JSONDecodeError as exc:
                    raise _CliUsageError(
                        f"Could not parse --bounds-json: {exc}"
                    ) from exc
                if not isinstance(bounds, dict):
                    raise _CliUsageError("--bounds-json must be a JSON object.")
            payload = verify_calculation(
                expression=args.expression,
                inputs=_parse_assignments(args.inputs, "--input"),
                output_unit=args.output_unit,
                claimed_result=args.claimed,
                rel_tol=args.rel_tol,
                abs_tol=args.abs_tol,
                bounds=bounds,
            )
        return _emit(payload)

    if args.command == "solve":
        if args.json_payload:
            payload = check_equation(**_load_json_arg(args.json_payload, "solve"))
        else:
            if not args.equation:
                parser.error("solve needs --equation or --json")
            payload = check_equation(
                equation=args.equation,
                variables=_parse_assignments(args.variables, "--var"),
                solve_for=args.solve_for,
                reference_expression=args.reference_expression,
                output_unit=args.output_unit,
            )
        return _emit(payload)

    if args.command == "convert":
        if args.json_payload:
            payload = convert_quantity(**_load_json_arg(args.json_payload, "convert"))
        else:
            if args.value is None or not args.from_unit or not args.to_unit:
                parser.error("convert needs VALUE FROM_UNIT TO_UNIT or --json")
            payload = convert_quantity(args.value, args.from_unit, args.to_unit)
        return _emit(payload)

    parser.error(f"Unknown command {args.command!r}")
    return 2



def main(argv: list[str] | None = None) -> int:
    try:
        return _main(argv)
    except _CliUsageError as exc:
        return _emit(_cli_error(str(exc)))


if __name__ == "__main__":
    raise SystemExit(main())
