"""Component 4: Result replication via ADK agent re-execution."""

from __future__ import annotations

import re
from typing import Any

from loguru import logger

from ..models import (
    ComponentResult,
    GroundTruth,
    MermaidGraph,
    Severity,
    ValidationFinding,
    ValidationStatus,
)

# Pattern to extract numbers with optional units from text
_NUMBER_RE = re.compile(
    r"(-?\d[\d,]*\.?\d*)\s*" r"(%|°C|km²|km2|m²|m2|ha|hectares?|m/yr|mm)?"
)

_AGENT_PROMPT = """\
Execute the following Earth Observation analysis using the
available GEE tools.  Report all intermediate and final
numerical results clearly, each on its own line with the
format: ``<description>: <number> <unit>``

**Question**
{question}

**Execution plan (Mermaid graph)**
{graph}

Execute the plan step by step.  For every computation that
produces a number, print the result.
"""


def _extract_numbers(text: str) -> list[dict[str, Any]]:
    """Pull (value, unit) pairs from agent output text."""
    results = []
    for m in _NUMBER_RE.finditer(text):
        raw = m.group(1).replace(",", "")
        try:
            val = float(raw)
        except ValueError:
            continue
        results.append(
            {
                "value": val,
                "unit": m.group(2) or "",
                "context": text[max(0, m.start() - 40) : m.end() + 20],
            }
        )
    return results


def _compare(
    actual: float,
    expected: float,
    tolerance: float,
) -> bool:
    if expected == 0:
        return abs(actual) <= tolerance
    return abs(actual - expected) / abs(expected) <= tolerance


class ReplicationChecker:
    """Re-run the analysis via the GEE agent and compare results."""

    def __init__(self, tolerance: float = 0.1):
        self.tolerance = tolerance

    async def check(
        self,
        question: str,
        graph: MermaidGraph,
        ground_truth: GroundTruth | None = None,
        response_text: str | None = None,
    ) -> ComponentResult:
        findings: list[ValidationFinding] = []
        metadata: dict[str, Any] = {}

        # Run the agent
        query = _AGENT_PROMPT.format(question=question, graph=graph.raw)

        try:
            from geostars.gee.agents.geostars_gee import (  # noqa: C0415
                main as agent_main,
            )

            response = await agent_main(query)
            metadata["agent_response"] = response
        except Exception as exc:  # noqa: BLE001
            logger.error(f"Agent execution failed: {exc}")
            findings.append(
                ValidationFinding(
                    component="replication",
                    check_name="agent_execution",
                    status=ValidationStatus.FAIL,
                    severity=Severity.CRITICAL,
                    message=f"Agent execution failed: {exc}",
                )
            )
            return ComponentResult(
                component="replication",
                status=ValidationStatus.FAIL,
                findings=findings,
                metadata=metadata,
            )

        # Extract numbers from response
        extracted = _extract_numbers(response)
        metadata["extracted_results"] = extracted
        findings.append(
            ValidationFinding(
                component="replication",
                check_name="result_extraction",
                status=ValidationStatus.PASS,
                severity=Severity.INFO,
                message=(
                    f"Extracted {len(extracted)} numerical "
                    f"result(s) from agent output."
                ),
            )
        )

        # Compare against ground truth
        if ground_truth:
            self._compare_ground_truth(extracted, ground_truth, findings)
        else:
            findings.append(
                ValidationFinding(
                    component="replication",
                    check_name="ground_truth",
                    status=ValidationStatus.SKIP,
                    severity=Severity.INFO,
                    message=("No ground truth provided; " "results reported only."),
                )
            )

        # Three-way truth table comparison
        if ground_truth and response_text is not None:
            self._build_truth_table(
                extracted, ground_truth, response_text, findings, metadata
            )

        return ComponentResult.from_findings("replication", findings, metadata)

    # -- ground truth comparison -----------------------------------

    def _compare_ground_truth(
        self,
        extracted: list[dict[str, Any]],
        ground_truth: GroundTruth,
        findings: list[ValidationFinding],
    ) -> None:
        values = [e["value"] for e in extracted]

        for step in ground_truth.steps:
            expected = step.expected_answer
            if not isinstance(expected, (int, float)):
                try:
                    expected = float(expected)
                except (ValueError, TypeError):
                    findings.append(
                        ValidationFinding(
                            component="replication",
                            check_name="ground_truth_step",
                            status=ValidationStatus.SKIP,
                            severity=Severity.INFO,
                            message=(
                                f"Cannot compare non-numeric "
                                f"expected answer for: "
                                f"{step.sub_question}"
                            ),
                        )
                    )
                    continue

            # Find the closest extracted value
            if not values:
                findings.append(
                    ValidationFinding(
                        component="replication",
                        check_name="ground_truth_step",
                        status=ValidationStatus.FAIL,
                        severity=Severity.CRITICAL,
                        message=(
                            f"No agent results to compare " f"for: {step.sub_question}"
                        ),
                        details={
                            "expected": expected,
                            "units": step.units,
                        },
                    )
                )
                continue

            closest = min(values, key=lambda v: abs(v - expected))
            match = _compare(closest, expected, self.tolerance)

            if match:
                findings.append(
                    ValidationFinding(
                        component="replication",
                        check_name="ground_truth_step",
                        status=ValidationStatus.PASS,
                        severity=Severity.INFO,
                        message=(
                            f"Match for '{step.sub_question}'"
                            f": got {closest}, "
                            f"expected {expected} "
                            f"{step.units} "
                            f"(tol={self.tolerance:.0%})."
                        ),
                        details={
                            "actual": closest,
                            "expected": expected,
                            "units": step.units,
                            "within_tolerance": True,
                        },
                    )
                )
            else:
                findings.append(
                    ValidationFinding(
                        component="replication",
                        check_name="ground_truth_step",
                        status=ValidationStatus.FAIL,
                        severity=Severity.CRITICAL,
                        message=(
                            f"Mismatch for "
                            f"'{step.sub_question}': "
                            f"got {closest}, "
                            f"expected {expected} "
                            f"{step.units} "
                            f"(tol={self.tolerance:.0%})."
                        ),
                        details={
                            "actual": closest,
                            "expected": expected,
                            "units": step.units,
                            "within_tolerance": False,
                        },
                    )
                )

        # Final QA
        if ground_truth.final_qa:
            exp_ans = ground_truth.final_qa.get("answer")
            if exp_ans is not None:
                try:
                    exp_val = float(exp_ans)
                except (ValueError, TypeError):
                    return
                if values:
                    closest = min(
                        values,
                        key=lambda v: abs(v - exp_val),
                    )
                    match = _compare(closest, exp_val, self.tolerance)
                    status = ValidationStatus.PASS if match else ValidationStatus.FAIL
                    severity = Severity.INFO if match else Severity.CRITICAL
                    findings.append(
                        ValidationFinding(
                            component="replication",
                            check_name="final_answer",
                            status=status,
                            severity=severity,
                            message=(
                                f"Final answer: "
                                f"got {closest}, "
                                f"expected {exp_val}."
                            ),
                            details={
                                "actual": closest,
                                "expected": exp_val,
                                "within_tolerance": match,
                            },
                        )
                    )

    # -- three-way truth table -------------------------------------

    _TRUTH_TABLE: dict[str, tuple[str, Severity, ValidationStatus]] = {
        "replicated_correctly": (
            "REP-02",
            Severity.INFO,
            ValidationStatus.PASS,
        ),
        "detected_incorrect": (
            "REP-03",
            Severity.CRITICAL,
            ValidationStatus.FAIL,
        ),
        "failed_replicate_false": (
            "REP-04",
            Severity.CRITICAL,
            ValidationStatus.FAIL,
        ),
        "replicated_a_false": (
            "REP-05",
            Severity.CRITICAL,
            ValidationStatus.FAIL,
        ),
        "failed_replicate_truth": (
            "REP-06",
            Severity.WARNING,
            ValidationStatus.WARN,
        ),
    }

    @staticmethod
    def _classify(
        actual_matches_expected: bool,
        gee_matches_expected: bool,
        actual_matches_gee: bool,
    ) -> str:
        """Return truth-table classification label."""
        if actual_matches_expected and gee_matches_expected:
            return "replicated_correctly"
        if actual_matches_expected and not gee_matches_expected:
            return "failed_replicate_truth"
        if not actual_matches_expected and gee_matches_expected:
            return "replicated_a_false"
        # actual != expected and gee != expected
        if actual_matches_gee:
            return "detected_incorrect"
        return "failed_replicate_false"

    def _build_truth_table(
        self,
        gee_extracted: list[dict[str, Any]],
        ground_truth: GroundTruth,
        response_text: str,
        findings: list[ValidationFinding],
        metadata: dict[str, Any],
    ) -> None:
        """Three-way comparison: expected vs GEE vs actual."""
        actual_extracted = _extract_numbers(response_text)
        actual_values = [e["value"] for e in actual_extracted]
        gee_values = [e["value"] for e in gee_extracted]

        truth_rows: list[dict[str, Any]] = []

        for step in ground_truth.steps:
            expected = step.expected_answer
            if not isinstance(expected, (int, float)):
                try:
                    expected = float(expected)
                except (ValueError, TypeError):
                    continue

            # Find closest GEE result
            if gee_values:
                gee_result = min(gee_values, key=lambda v: abs(v - expected))
            else:
                gee_result = float("nan")

            # Find closest actual result
            if actual_values:
                actual = min(
                    actual_values,
                    key=lambda v: abs(v - expected),
                )
            else:
                actual = float("nan")

            exp_gee = _compare(gee_result, expected, self.tolerance)
            exp_act = _compare(actual, expected, self.tolerance)
            gee_act = _compare(gee_result, actual, self.tolerance)

            classification = self._classify(exp_act, exp_gee, gee_act)
            code, severity, status = self._TRUTH_TABLE[classification]

            row = {
                "expected": expected,
                "gee_result": gee_result,
                "actual": actual,
                "classification": classification,
                "expected_gee_match": exp_gee,
                "expected_actual_match": exp_act,
                "gee_actual_match": gee_act,
            }
            truth_rows.append(row)

            findings.append(
                ValidationFinding(
                    component="replication",
                    check_name="truth_table",
                    status=status,
                    severity=severity,
                    message=(
                        f"{code}: {classification} for "
                        f"'{step.sub_question}' "
                        f"(expected={expected}, "
                        f"gee={gee_result}, "
                        f"actual={actual})."
                    ),
                    details=row,
                )
            )

        metadata["truth_table"] = truth_rows
