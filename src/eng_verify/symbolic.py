"""Symbolic construction from a validated AST, plus a solve timeout guard.

SymPy expressions are built programmatically node by node. User strings are
never handed to a SymPy parser. Decimal constants become Rational values so
solving stays exact where sensible.

Timeout: on Unix, in the main thread, SIGALRM bounds symbolic solving.
Elsewhere (Windows, worker threads) solving runs in a spawned worker
process that is terminated at the deadline, so the timeout is hard on
every platform. Exponent and polynomial-degree caps run before solving
so runaway powers are rejected before any huge number is built.
"""

from __future__ import annotations

import ast
import multiprocessing
import queue as queue_module
import signal
import threading
import time
from contextlib import contextmanager

import sympy as sp

from .errors import VerifyError
from .parser import CONSTANTS, check_power_magnitude

MAX_POLYNOMIAL_DEGREE = 100
SOLVE_TIMEOUT_SECONDS = 5.0
# Spawn cold start (interpreter + SymPy import) is not solving; on Windows
# it can exceed a short solve deadline, so readiness gets its own budget.
WORKER_STARTUP_TIMEOUT_SECONDS = 30.0

_FUNCTIONS = {
    "sin": sp.sin,
    "cos": sp.cos,
    "tan": sp.tan,
    "asin": sp.asin,
    "acos": sp.acos,
    "atan": sp.atan,
    "atan2": sp.atan2,
    "sinh": sp.sinh,
    "cosh": sp.cosh,
    "tanh": sp.tanh,
    "sqrt": sp.sqrt,
    "exp": sp.exp,
    "log": sp.log,
    "ln": sp.log,
    "log10": lambda x: sp.log(x, 10),
    "abs": sp.Abs,
    "min": sp.Min,
    "max": sp.Max,
    "cbrt": lambda x: sp.real_root(x, 3),
}


@contextmanager
def solve_timeout(seconds: float = 5.0):
    can_alarm = (
        hasattr(signal, "SIGALRM")
        and threading.current_thread() is threading.main_thread()
    )
    if not can_alarm:
        yield
        return

    def _handler(signum, frame):
        raise VerifyError(
            "SYMBOLIC_TIMEOUT",
            f"Symbolic solving exceeded {seconds:g} seconds and was stopped.",
            "Simplify the equation or supply more variables numerically.",
        )

    previous = signal.signal(signal.SIGALRM, _handler)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def _as_fraction(value):
    from fractions import Fraction

    if isinstance(value, sp.Rational):
        return Fraction(int(value.p), int(value.q))
    return float(value)


def build_symbolic(node: ast.AST, symbols: dict[str, sp.Symbol]):
    if isinstance(node, ast.Constant):
        return sp.Rational(str(node.value))
    if isinstance(node, ast.Name):
        if node.id == "pi":
            return sp.pi
        if node.id == "e" and "e" not in symbols:
            return sp.E
        if node.id not in symbols:
            symbols[node.id] = sp.Symbol(node.id, real=True)
        return symbols[node.id]
    if isinstance(node, ast.UnaryOp):
        operand = build_symbolic(node.operand, symbols)
        return -operand if isinstance(node.op, ast.USub) else operand
    if isinstance(node, ast.BinOp):
        left = build_symbolic(node.left, symbols)
        right = build_symbolic(node.right, symbols)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.Pow):
            if right.is_number:
                # Overflow here means a huge exponent, never a pass.
                try:
                    exponent_value = float(right)
                except (TypeError, ValueError, OverflowError) as exc:
                    raise VerifyError(
                        "EXPONENT_TOO_LARGE",
                        "Exponent exceeds the safety limit.",
                        "This guard stops runaway powers such as 9**9**9.",
                    ) from exc
                check_power_magnitude(2, exponent_value)
                if left.is_number:
                    if left.is_real is not True or left.is_finite is not True:
                        raise VerifyError(
                            "NUMERIC_ERROR",
                            "Power base is not a finite real number.",
                            "Engineering quantities here must be real and finite; "
                            "check for division by zero or a complex result.",
                        )
                    check_power_magnitude(
                        _as_fraction(left), exponent_value
                    )
            return left**right
    if isinstance(node, ast.Call):
        name = node.func.id
        args = [build_symbolic(arg, symbols) for arg in node.args]
        if name == "log" and len(args) == 2:
            return sp.log(args[0], args[1])
        return _FUNCTIONS[name](*args)
    raise VerifyError("FORBIDDEN_SYNTAX", f"Unsupported syntax: {type(node).__name__}.")


def _numeric_solutions(symbolic, symbols, solve_for, substitutions):
    subs = {
        symbols[name]: sp.Rational(str(value))
        for name, value in substitutions.items()
        if name in symbols and name != solve_for
    }
    numeric_values: list[float] = []
    for sol in symbolic:
        if sol is None:
            continue
        evaluated = sol.subs(subs)
        if evaluated.free_symbols:
            continue
        try:
            numeric = complex(evaluated.evalf())
        except (TypeError, ValueError):
            continue
        if (
            abs(numeric.imag) < 1e-12
            and numeric.real == numeric.real
            and abs(numeric.real) != float("inf")
        ):
            numeric_values.append(float(numeric.real))
    return numeric_values


def _solve_equation(equation, target, symbols, solve_for, substitutions):
    try:
        degree = sp.Poly(equation.lhs - equation.rhs, target).degree()
    except sp.PolynomialError:
        degree = None
    if degree is not None and degree > MAX_POLYNOMIAL_DEGREE:
        raise VerifyError(
            "EXPONENT_TOO_LARGE",
            f"Polynomial degree {degree} exceeds the safety limit of "
            f"{MAX_POLYNOMIAL_DEGREE}.",
            "Split the equation or solve a lower-degree form.",
        )
    try:
        symbolic = sp.solve(equation, target, dict=False)
    except VerifyError:
        raise
    except Exception as exc:  # SymPy raises many shapes here
        raise VerifyError(
            "SYMBOLIC_SOLVE_FAILED",
            f"Could not solve symbolically for {solve_for!r}: {exc}.",
            "Check the equation form, or supply the variable numerically.",
        ) from exc
    if isinstance(symbolic, dict):
        symbolic = [symbolic.get(target)]
    symbolic_strings = [str(sol) for sol in symbolic if sol is not None]
    numeric_values = _numeric_solutions(symbolic, symbols, solve_for, substitutions)
    return symbolic_strings, numeric_values


def _solve_worker(lhs_tree, rhs_tree, solve_for, substitutions, queue):
    # Build inside the worker so a runaway build is also terminable;
    # AST nodes and plain dicts pickle cleanly across spawn.
    symbols: dict[str, sp.Symbol] = {
        name: sp.Symbol(name, real=True)
        for name in {solve_for, *substitutions}
    }
    queue.put(("ready",))
    try:
        lhs = build_symbolic(lhs_tree, symbols)
        rhs = build_symbolic(rhs_tree, symbols)
        result = _solve_equation(
            sp.Eq(lhs, rhs), symbols[solve_for], symbols, solve_for, substitutions
        )
        queue.put(("ok", result))
    except VerifyError as exc:
        queue.put(("error", exc.diagnostic.code, exc.diagnostic.message,
                   exc.diagnostic.hint))
    except Exception as exc:  # noqa: BLE001 -- worker boundary: report, never hang parent
        queue.put(("error", "SYMBOLIC_SOLVE_FAILED", str(exc), ""))


def _queue_get(queue, process, timeout):
    # A dead worker will never put a payload; fail fast instead of
    # waiting out the startup budget for a crash.
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise queue_module.Empty
        try:
            return queue.get(timeout=min(remaining, 0.1))
        except queue_module.Empty:
            if not process.is_alive():
                try:
                    # Payload can lag process exit in the pipe buffer.
                    return queue.get(timeout=0.5)
                except queue_module.Empty:
                    pass
                raise VerifyError(
                    "SYMBOLIC_SOLVE_FAILED",
                    f"Symbolic worker exited with code {process.exitcode} "
                    "before returning a result.",
                    "Retry; if it persists, simplify the equation.",
                ) from None


def _solve_in_worker(lhs_tree, rhs_tree, solve_for, substitutions,
                     timeout=SOLVE_TIMEOUT_SECONDS):
    # SIGALRM does not exist on Windows and only fires on the main thread,
    # so elsewhere a spawned worker gives a hard, terminable deadline.
    # Read the queue before joining: joining first deadlocks when a large
    # result fills the OS pipe buffer.
    context = multiprocessing.get_context("spawn")
    queue = context.Queue()
    process = context.Process(
        target=_solve_worker,
        args=(lhs_tree, rhs_tree, solve_for, substitutions, queue),
        daemon=True,
    )
    process.start()
    try:
        try:
            # Deadline starts at readiness, not process start, so spawn
            # cold start cannot consume the solve budget on Windows.
            ready = _queue_get(queue, process, WORKER_STARTUP_TIMEOUT_SECONDS)
            if ready[0] != "ready":
                payload = ready
            else:
                payload = _queue_get(queue, process, timeout)
        except queue_module.Empty:
            process.terminate()
            process.join(1.0)
            if process.is_alive():
                process.kill()
                process.join()
            raise VerifyError(
                "SYMBOLIC_TIMEOUT",
                f"Symbolic solving exceeded {timeout:g} seconds "
                "and was stopped.",
                "Simplify the equation or supply more variables numerically.",
            ) from None
        process.join(1.0)
        if process.is_alive():
            process.terminate()
            process.join()
    finally:
        queue.close()
    if payload[0] == "error":
        raise VerifyError(payload[1], payload[2], payload[3])
    return payload[1]


def solve_symbolically(lhs_tree, rhs_tree, solve_for: str, substitutions: dict):
    """Return (symbolic_solution_strings, numeric_values_in_SI).

    substitutions maps variable names to SI magnitudes (floats). Symbolic
    solutions keep all variables; numeric solutions substitute known values.
    """
    can_alarm = (
        hasattr(signal, "SIGALRM")
        and threading.current_thread() is threading.main_thread()
    )
    if not can_alarm:
        return _solve_in_worker(lhs_tree, rhs_tree, solve_for, substitutions,
                                timeout=SOLVE_TIMEOUT_SECONDS)
    # Pre-seed so a variable named 'e' or 'pi' is not shadowed by constants.
    symbols: dict[str, sp.Symbol] = {
        name: sp.Symbol(name, real=True)
        for name in {solve_for, *substitutions}
    }
    with solve_timeout(SOLVE_TIMEOUT_SECONDS):
        lhs = build_symbolic(lhs_tree, symbols)
        rhs = build_symbolic(rhs_tree, symbols)
        return _solve_equation(
            sp.Eq(lhs, rhs), symbols[solve_for], symbols, solve_for, substitutions
        )


__all__ = ["CONSTANTS", "build_symbolic", "solve_symbolically", "solve_timeout"]
