"""Shared data models for the validation pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ValidationStatus(Enum):
    """Outcome of a single check or an entire component."""

    PASS = "pass"
    FAIL = "fail"
    WARN = "warn"
    SKIP = "skip"

    @property
    def rank(self) -> int:
        """Numeric rank for severity comparison (higher = worse)."""
        return _STATUS_RANKS[self]


_STATUS_RANKS: dict[ValidationStatus, int] = {
    ValidationStatus.PASS: 0,
    ValidationStatus.SKIP: 1,
    ValidationStatus.WARN: 2,
    ValidationStatus.FAIL: 3,
}


class Severity(Enum):
    """How serious a finding is."""

    CRITICAL = "critical"
    WARNING = "warning"
    INFO = "info"


# ------------------------------------------------------------------
# Findings and component results
# ------------------------------------------------------------------
@dataclass
class ValidationFinding:
    """A single observation produced by a checker."""

    component: str
    check_name: str
    status: ValidationStatus
    severity: Severity
    message: str
    details: dict[str, Any] | None = None


@dataclass
class ComponentResult:
    """Aggregated output of one validation component."""

    component: str
    status: ValidationStatus
    findings: list[ValidationFinding] = field(default_factory=list)
    corrections: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_findings(
        cls,
        component: str,
        findings: list[ValidationFinding],
        metadata: dict[str, Any] | None = None,
    ) -> ComponentResult:
        """Build a result with status derived from findings."""
        if any(f.severity == Severity.CRITICAL for f in findings):
            status = ValidationStatus.FAIL
        elif any(f.severity == Severity.WARNING for f in findings):
            status = ValidationStatus.WARN
        else:
            status = ValidationStatus.PASS
        return cls(
            component=component,
            status=status,
            findings=findings,
            metadata=metadata or {},
        )

    @classmethod
    def skip(
        cls,
        component: str,
        reason: str = "",
    ) -> ComponentResult:
        """Create a SKIP placeholder for a component."""
        return cls(
            component=component,
            status=ValidationStatus.SKIP,
            findings=[],
            metadata={"reason": reason} if reason else {},
        )


# ------------------------------------------------------------------
# Mermaid graph representation
# ------------------------------------------------------------------
@dataclass
class MermaidNode:
    """A node in a parsed Mermaid DAG."""

    id: str
    label: str
    node_type: str = "operation"  # dataset | operation | result


@dataclass
class MermaidEdge:
    """A directed edge in a parsed Mermaid DAG."""

    source: str
    target: str
    label: str | None = None


@dataclass
class MermaidGraph:
    """Parsed Mermaid directed acyclic graph."""

    nodes: list[MermaidNode] = field(default_factory=list)
    edges: list[MermaidEdge] = field(default_factory=list)
    raw: str = ""

    # -- convenience helpers ----------------------------------------

    def _node_ids_with_incoming(self) -> set[str]:
        return {e.target for e in self.edges}

    def _node_ids_with_outgoing(self) -> set[str]:
        return {e.source for e in self.edges}

    def dataset_nodes(self) -> list[MermaidNode]:
        """Return nodes classified as datasets."""
        return [n for n in self.nodes if n.node_type == "dataset"]

    def root_nodes(self) -> list[MermaidNode]:
        """Nodes with no incoming edges."""
        incoming = self._node_ids_with_incoming()
        return [n for n in self.nodes if n.id not in incoming]

    def leaf_nodes(self) -> list[MermaidNode]:
        """Nodes with no outgoing edges."""
        outgoing = self._node_ids_with_outgoing()
        return [n for n in self.nodes if n.id not in outgoing]

    def orphan_nodes(self) -> list[MermaidNode]:
        """Nodes with neither incoming nor outgoing edges."""
        connected = self._node_ids_with_incoming() | (self._node_ids_with_outgoing())
        return [n for n in self.nodes if n.id not in connected]


# ------------------------------------------------------------------
# Ground-truth data
# ------------------------------------------------------------------
@dataclass
class GroundTruthStep:
    """A single sub-step with an expected numerical answer."""

    sub_question: str
    expected_answer: float | str
    units: str = ""


@dataclass
class GroundTruth:
    """Expected answers for a refined question."""

    steps: list[GroundTruthStep] = field(default_factory=list)
    final_qa: dict[str, Any] = field(default_factory=dict)


# ------------------------------------------------------------------
# Pipeline-level result
# ------------------------------------------------------------------
@dataclass
class ValidationPipelineResult:
    """Full result of running all validation components."""

    question_id: str
    question: str
    graph: MermaidGraph | None = None
    components: list[ComponentResult] = field(default_factory=list)
    corrections_applied: list[str] = field(default_factory=list)
    final_graph: MermaidGraph | None = None
    overall_status: ValidationStatus = ValidationStatus.SKIP
    correction_timeline: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a plain dictionary."""
        return {
            "question_id": self.question_id,
            "question": self.question,
            "overall_status": self.overall_status.value,
            "components": [
                {
                    "component": c.component,
                    "status": c.status.value,
                    "findings": [
                        {
                            "check_name": f.check_name,
                            "status": f.status.value,
                            "severity": f.severity.value,
                            "message": f.message,
                            "details": f.details,
                        }
                        for f in c.findings
                    ],
                    "corrections": c.corrections,
                    "metadata": c.metadata,
                }
                for c in self.components
            ],
            "corrections_applied": self.corrections_applied,
            "graphs": {
                "original": (self.graph.raw if self.graph else None),
                "corrected": (self.final_graph.raw if self.final_graph else None),
            },
            "correction_timeline": self.correction_timeline,
            "summary": self.summary(),
        }

    def summary(self) -> str:
        """Produce a human-readable text report."""
        lines: list[str] = [
            f"Validation: {self.question_id}  "
            f"[{self.overall_status.value.upper()}]",
            f"Question:   {self.question[:80]}...",
            "",
        ]
        for comp in self.components:
            lines.append(f"  {comp.component:<18} " f"{comp.status.value.upper()}")
            for f in comp.findings:
                marker = {
                    ValidationStatus.PASS: "+",
                    ValidationStatus.FAIL: "X",
                    ValidationStatus.WARN: "!",
                    ValidationStatus.SKIP: "-",
                }.get(f.status, "?")
                lines.append(f"    [{marker}] {f.check_name}: {f.message}")
            if comp.corrections:
                for c in comp.corrections:
                    lines.append(f"    (corrected) {c}")

        if self.corrections_applied:
            lines.append("")
            lines.append("Corrections applied:")
            for c in self.corrections_applied:
                lines.append(f"  - {c}")

        return "\n".join(lines)
