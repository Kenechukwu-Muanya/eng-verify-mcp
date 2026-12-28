"""Diagnostic and error types for eng-verify.

Every failure mode is machine readable: a severity, a stable code, a human
message, and a remediation hint an agent can act on without guessing.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Diagnostic:
    severity: str  # INFO, WARN, FAIL, ERROR
    code: str
    message: str
    hint: str = ""

    def to_dict(self) -> dict:
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "hint": self.hint,
        }


class VerifyError(Exception):
    """An error that maps directly onto a diagnostic in the output payload."""

    def __init__(self, code: str, message: str, hint: str = "", severity: str = "ERROR"):
        super().__init__(message)
        self.diagnostic = Diagnostic(severity=severity, code=code, message=message, hint=hint)


SEVERITY_RANK = {"INFO": 0, "PASS": 0, "WARN": 1, "FAIL": 2, "ERROR": 3}


def aggregate_status(diagnostics: list[Diagnostic]) -> str:
    """ERROR > FAIL > WARN > PASS."""
    worst = "PASS"
    for diag in diagnostics:
        if SEVERITY_RANK.get(diag.severity, 0) > SEVERITY_RANK[worst]:
            worst = diag.severity
    return worst
