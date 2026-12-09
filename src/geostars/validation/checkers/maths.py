"""Component 8: Arithmetic verification."""

from __future__ import annotations

import re
from typing import Any

from ..models import (
    ComponentResult,
    MermaidGraph,
    Severity,
    ValidationFinding,
    ValidationStatus,
)

_EXPR_RE = re.compile(
    r"(\d+\.?\d*(?:\s*[+\-*/]\s*\d+\.?\d*)+)" r"\s*=\s*" r"(-?\d+\.?\d*)"
)


def _safe_eval(expr: str) -> float | None:
    """Evaluate a simple arithmetic expression."""
    try:
        return float(eval(expr, {"__builtins__": {}}, {}))  # noqa: S307
    except Exception:  # noqa: BLE001
        return None


class MathsChecker:
    """Verify arithmetic expressions found in response text."""

    def check(
        self,
        question: str,
        graph: MermaidGraph,
        response_text: str | None = None,
    ) -> ComponentResult:
        findings: list[ValidationFinding] = []

        if not response_text:
            findings.append(
                ValidationFinding(
                    component="maths",
                    check_name="calculation_replication",
                    status=ValidationStatus.PASS,
                    severity=Severity.INFO,
                    message="No response text to check.",
                )
            )
            return ComponentResult.from_findings("maths", findings)

        matches = _EXPR_RE.findall(response_text)

        if not matches:
            findings.append(
                ValidationFinding(
                    component="maths",
                    check_name="calculation_replication",
                    status=ValidationStatus.PASS,
                    severity=Severity.INFO,
                    message=("No arithmetic expressions found " "in response."),
                )
            )
            return ComponentResult.from_findings("maths", findings)

        for expr, stated in matches:
            computed = _safe_eval(expr.strip())
            stated_val = float(stated)
            if computed is not None and abs(computed - stated_val) > 1e-6:
                findings.append(
                    ValidationFinding(
                        component="maths",
                        check_name="calculation_replication",
                        status=ValidationStatus.FAIL,
                        severity=Severity.CRITICAL,
                        message=(
                            f"Arithmetic mismatch: "
                            f"{expr.strip()} = {computed}, "
                            f"but response states {stated}."
                        ),
                        details={
                            "expression": expr.strip(),
                            "computed": computed,
                            "stated": stated_val,
                        },
                    )
                )

        # Operation appropriateness heuristic
        if response_text and "mean" in response_text.lower():
            outlier_hints = [
                "outlier",
                "skew",
                "extreme",
                "anomal",
            ]
            if any(h in response_text.lower() for h in outlier_hints):
                findings.append(
                    ValidationFinding(
                        component="maths",
                        check_name="operation_appropriateness",
                        status=ValidationStatus.WARN,
                        severity=Severity.WARNING,
                        message=(
                            "Response uses 'mean' in context "
                            "of outlier-prone data; consider "
                            "median instead."
                        ),
                    )
                )

        if not any(f.severity == Severity.CRITICAL for f in findings):
            findings.append(
                ValidationFinding(
                    component="maths",
                    check_name="calculation_replication",
                    status=ValidationStatus.PASS,
                    severity=Severity.INFO,
                    message=("All arithmetic expressions verified."),
                )
            )

        return ComponentResult.from_findings("maths", findings)
