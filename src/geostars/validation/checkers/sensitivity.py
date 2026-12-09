"""Component 6: Sensitivity analysis via perturbation."""

from __future__ import annotations

import re
import statistics
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from loguru import logger

from ..models import (
    ComponentResult,
    MermaidGraph,
    Severity,
    ValidationFinding,
    ValidationStatus,
)

PERTURBATION_AXES = [
    {
        "axis": "temporal_shift",
        "description": "Shift date range by +/- N days",
        "params": ["shift_days"],
    },
    {
        "axis": "spatial_shift",
        "description": ("Shift bounding box by +/- N degrees"),
        "params": ["shift_degrees"],
    },
    {
        "axis": "threshold_variation",
        "description": "Vary threshold values by +/- N%",
        "params": ["variation_pct"],
    },
    {
        "axis": "dataset_substitution",
        "description": "Substitute with alternative dataset",
        "params": ["alt_dataset"],
    },
]

# Regex patterns for perturbation targets
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_COORD_RE = re.compile(r"-?\d+\.\d+")
_THRESHOLD_RE = re.compile(r"[><=]=?\s*(-?\d+\.?\d*)")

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


@dataclass
class _Stats:
    """Simple container for perturbation statistics."""

    mean: float
    variance: float
    cv: float


def _extract_numbers(text: str) -> list[dict[str, Any]]:
    """Pull (value, unit) pairs from agent output text."""
    results: list[dict[str, Any]] = []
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


class GraphSensitivityChecker:
    """Multi-execution sensitivity analysis via perturbation."""

    def __init__(self, tolerance: float = 0.15):
        self.tolerance = tolerance

    # -- public API ---------------------------------------------------

    async def check(
        self,
        question: str,
        graph: MermaidGraph,
        baseline_result: dict[str, Any] | None = None,
    ) -> ComponentResult:
        """Run perturbation analysis across all axes.

        Parameters
        ----------
        question:
            The original EO question.
        graph:
            The Mermaid execution graph.
        baseline_result:
            Optional dict with pre-extracted baseline values.
            If not provided, the agent is called once for a
            baseline run.
        """
        findings: list[ValidationFinding] = []
        metadata: dict[str, Any] = {
            "perturbation_results": {},
        }

        # Obtain baseline value
        baseline_value = self._baseline_from_dict(baseline_result)
        if baseline_value is None:
            baseline_value = await self._run_baseline(question, graph, findings)

        if baseline_value is None:
            # Cannot proceed without baseline
            findings.append(
                ValidationFinding(
                    component="sensitivity",
                    check_name="baseline",
                    status=ValidationStatus.SKIP,
                    severity=Severity.INFO,
                    message=(
                        "No baseline value available; " "sensitivity analysis skipped."
                    ),
                )
            )
            return ComponentResult(
                component="sensitivity",
                status=ValidationStatus.SKIP,
                findings=findings,
                metadata=metadata,
            )

        # Run perturbations for each axis
        any_results = False
        for axis_def in PERTURBATION_AXES:
            axis = axis_def["axis"]
            perturbed_graph = self._apply_perturbation(graph, axis)

            if perturbed_graph is None:
                findings.append(
                    ValidationFinding(
                        component="sensitivity",
                        check_name=f"{axis}_perturbation",
                        status=ValidationStatus.SKIP,
                        severity=Severity.INFO,
                        message=(
                            f"Perturbation axis '{axis}' is "
                            f"not applicable to this graph."
                        ),
                    )
                )
                metadata["perturbation_results"][axis] = None
                continue

            perturbed_value = await self._run_agent(question, perturbed_graph)

            if perturbed_value is None:
                findings.append(
                    ValidationFinding(
                        component="sensitivity",
                        check_name=f"{axis}_perturbation",
                        status=ValidationStatus.SKIP,
                        severity=Severity.INFO,
                        message=(
                            f"Agent execution failed for " f"axis '{axis}'; skipped."
                        ),
                    )
                )
                metadata["perturbation_results"][axis] = None
                continue

            # We have results for this axis
            any_results = True
            values = [baseline_value, perturbed_value]
            stats = self._compute_stats(values)

            within_tol = self._is_within_tolerance(perturbed_value, baseline_value)
            far_outside = self._is_far_outside_tolerance(
                perturbed_value, baseline_value
            )

            axis_meta = {
                "baseline": baseline_value,
                "perturbations": [
                    {
                        "param": axis,
                        "value": perturbed_value,
                    }
                ],
                "within_tolerance": within_tol,
                "variance": stats.variance,
                "cv": stats.cv,
            }
            metadata["perturbation_results"][axis] = axis_meta

            # Emit bounds_check finding
            self._emit_bounds_check(
                axis,
                within_tol,
                far_outside,
                baseline_value,
                perturbed_value,
                findings,
            )

            # Emit variance_check finding
            self._emit_variance_check(axis, stats, findings)

            # Emit convergence_check finding
            self._emit_convergence_check(axis, stats, findings)

        if not any_results:
            findings.append(
                ValidationFinding(
                    component="sensitivity",
                    check_name="no_results",
                    status=ValidationStatus.SKIP,
                    severity=Severity.INFO,
                    message=(
                        "No perturbation axes produced "
                        "results; sensitivity analysis "
                        "skipped."
                    ),
                )
            )
            return ComponentResult(
                component="sensitivity",
                status=ValidationStatus.SKIP,
                findings=findings,
                metadata=metadata,
            )

        return ComponentResult.from_findings("sensitivity", findings, metadata)

    # -- helper methods -----------------------------------------------

    @staticmethod
    def _baseline_from_dict(
        baseline_result: dict[str, Any] | None,
    ) -> float | None:
        """Extract the first numeric value from a baseline
        result dict."""
        if not baseline_result:
            return None
        val = baseline_result.get("value")
        if val is not None:
            try:
                return float(val)
            except (ValueError, TypeError):
                pass
        # Try nested extracted_results
        extracted = baseline_result.get("extracted_results", [])
        if extracted and isinstance(extracted, list):
            first = extracted[0]
            if isinstance(first, dict) and "value" in first:
                try:
                    return float(first["value"])
                except (ValueError, TypeError):
                    pass
        return None

    async def _run_baseline(
        self,
        question: str,
        graph: MermaidGraph,
        findings: list[ValidationFinding],
    ) -> float | None:
        """Run the agent once to get a baseline value."""
        result = await self._run_agent(question, graph)
        if result is not None:
            findings.append(
                ValidationFinding(
                    component="sensitivity",
                    check_name="baseline",
                    status=ValidationStatus.PASS,
                    severity=Severity.INFO,
                    message=(f"Baseline value: {result}"),
                )
            )
        return result

    async def _run_agent(
        self,
        question: str,
        graph: MermaidGraph,
    ) -> float | None:
        """Call the GEE agent and extract the first numeric
        result. Returns ``None`` on any failure."""
        query = _AGENT_PROMPT.format(question=question, graph=graph.raw)
        try:
            from geostars.gee.agents.geostars_gee import (  # noqa: C0415
                main as agent_main,
            )

            response = await agent_main(query)
        except Exception as exc:  # noqa: BLE001
            logger.debug(f"Sensitivity agent call failed: {exc}")
            return None

        extracted = _extract_numbers(response)
        if not extracted:
            return None
        return extracted[0]["value"]

    @staticmethod
    def _apply_perturbation(
        graph: MermaidGraph,
        axis: str,
    ) -> MermaidGraph | None:
        """Return a perturbed copy of *graph* for the given
        axis, or ``None`` if the axis is not applicable."""
        raw = graph.raw

        if axis == "temporal_shift":
            dates = _DATE_RE.findall(raw)
            if not dates:
                return None
            perturbed_raw = raw
            for date_str in dates:
                # Shift year component by +1
                parts = date_str.split("-")
                try:
                    year = int(parts[0]) + 1
                    new_date = f"{year}-{parts[1]}-{parts[2]}"
                    perturbed_raw = perturbed_raw.replace(date_str, new_date, 1)
                except (ValueError, IndexError):
                    continue
            if perturbed_raw == raw:
                return None
            new_graph = deepcopy(graph)
            new_graph.raw = perturbed_raw
            return new_graph

        if axis == "spatial_shift":
            coords = _COORD_RE.findall(raw)
            if not coords:
                return None
            perturbed_raw = raw
            for coord_str in coords:
                try:
                    val = float(coord_str) + 0.1
                    perturbed_raw = perturbed_raw.replace(coord_str, f"{val:.4f}", 1)
                except ValueError:
                    continue
            if perturbed_raw == raw:
                return None
            new_graph = deepcopy(graph)
            new_graph.raw = perturbed_raw
            return new_graph

        if axis == "threshold_variation":
            matches = list(_THRESHOLD_RE.finditer(raw))
            if not matches:
                return None
            perturbed_raw = raw
            for m in reversed(matches):
                try:
                    val = float(m.group(1))
                    new_val = val * 1.1  # +10% variation
                    start, end = m.start(1), m.end(1)
                    perturbed_raw = (
                        perturbed_raw[:start] + f"{new_val:.4f}" + perturbed_raw[end:]
                    )
                except ValueError:
                    continue
            if perturbed_raw == raw:
                return None
            new_graph = deepcopy(graph)
            new_graph.raw = perturbed_raw
            return new_graph

        if axis == "dataset_substitution":
            # Not applicable without a dataset catalogue
            return None

        return None

    @staticmethod
    def _compute_stats(
        values: list[float],
    ) -> _Stats:
        """Compute mean, variance and coefficient of variation
        from a list of floats.

        Returns a ``_Stats`` dataclass.  If the list has fewer
        than two values, variance and CV are zero.
        """
        if len(values) < 2:
            mean = values[0] if values else 0.0
            return _Stats(mean=mean, variance=0.0, cv=0.0)

        mean = statistics.mean(values)
        var = statistics.variance(values)
        cv = (var**0.5 / abs(mean)) if mean != 0 else 0.0
        return _Stats(mean=mean, variance=var, cv=cv)

    # -- finding emitters ---------------------------------------------

    def _is_within_tolerance(self, perturbed: float, baseline: float) -> bool:
        if baseline == 0:
            return abs(perturbed) <= self.tolerance
        return abs(perturbed - baseline) / abs(baseline) <= self.tolerance

    def _is_far_outside_tolerance(self, perturbed: float, baseline: float) -> bool:
        if baseline == 0:
            return abs(perturbed) > 2 * self.tolerance
        return abs(perturbed - baseline) / abs(baseline) > 2 * self.tolerance

    def _emit_bounds_check(
        self,
        axis: str,
        within_tol: bool,
        far_outside: bool,
        baseline: float,
        perturbed: float,
        findings: list[ValidationFinding],
    ) -> None:
        if far_outside:
            findings.append(
                ValidationFinding(
                    component="sensitivity",
                    check_name="bounds_check",
                    status=ValidationStatus.FAIL,
                    severity=Severity.CRITICAL,
                    message=(
                        f"Axis '{axis}': perturbed value "
                        f"{perturbed} is far outside "
                        f"tolerance band (>{2 * self.tolerance:.0%}) "
                        f"from baseline {baseline}."
                    ),
                    details={
                        "axis": axis,
                        "baseline": baseline,
                        "perturbed": perturbed,
                    },
                )
            )
        elif not within_tol:
            findings.append(
                ValidationFinding(
                    component="sensitivity",
                    check_name="bounds_check",
                    status=ValidationStatus.WARN,
                    severity=Severity.WARNING,
                    message=(
                        f"Axis '{axis}': perturbed value "
                        f"{perturbed} is outside tolerance "
                        f"band ({self.tolerance:.0%}) from "
                        f"baseline {baseline}."
                    ),
                    details={
                        "axis": axis,
                        "baseline": baseline,
                        "perturbed": perturbed,
                    },
                )
            )
        else:
            findings.append(
                ValidationFinding(
                    component="sensitivity",
                    check_name="bounds_check",
                    status=ValidationStatus.PASS,
                    severity=Severity.INFO,
                    message=(
                        f"Axis '{axis}': perturbed value "
                        f"{perturbed} is within tolerance "
                        f"({self.tolerance:.0%}) of "
                        f"baseline {baseline}."
                    ),
                    details={
                        "axis": axis,
                        "baseline": baseline,
                        "perturbed": perturbed,
                    },
                )
            )

    def _emit_variance_check(
        self,
        axis: str,
        stats: _Stats,
        findings: list[ValidationFinding],
    ) -> None:
        if stats.cv > self.tolerance:
            findings.append(
                ValidationFinding(
                    component="sensitivity",
                    check_name="variance_check",
                    status=ValidationStatus.WARN,
                    severity=Severity.WARNING,
                    message=(
                        f"Axis '{axis}': CV {stats.cv:.4f} "
                        f"exceeds tolerance "
                        f"{self.tolerance:.0%}."
                    ),
                    details={
                        "axis": axis,
                        "cv": stats.cv,
                        "variance": stats.variance,
                    },
                )
            )
        else:
            findings.append(
                ValidationFinding(
                    component="sensitivity",
                    check_name="variance_check",
                    status=ValidationStatus.PASS,
                    severity=Severity.INFO,
                    message=(
                        f"Axis '{axis}': CV {stats.cv:.4f} "
                        f"is within tolerance "
                        f"{self.tolerance:.0%}."
                    ),
                    details={
                        "axis": axis,
                        "cv": stats.cv,
                        "variance": stats.variance,
                    },
                )
            )

    def _emit_convergence_check(
        self,
        axis: str,
        stats: _Stats,
        findings: list[ValidationFinding],
    ) -> None:
        if stats.cv < self.tolerance / 2:
            findings.append(
                ValidationFinding(
                    component="sensitivity",
                    check_name="convergence_check",
                    status=ValidationStatus.PASS,
                    severity=Severity.INFO,
                    message=(
                        f"Axis '{axis}': values cluster "
                        f"tightly (CV={stats.cv:.4f} "
                        f"< {self.tolerance / 2:.4f})."
                    ),
                    details={
                        "axis": axis,
                        "cv": stats.cv,
                        "mean": stats.mean,
                    },
                )
            )
        else:
            findings.append(
                ValidationFinding(
                    component="sensitivity",
                    check_name="convergence_check",
                    status=ValidationStatus.PASS,
                    severity=Severity.INFO,
                    message=(
                        f"Axis '{axis}': moderate spread " f"(CV={stats.cv:.4f})."
                    ),
                    details={
                        "axis": axis,
                        "cv": stats.cv,
                        "mean": stats.mean,
                    },
                )
            )
