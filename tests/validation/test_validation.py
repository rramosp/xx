"""Tests for the validation models, checkers, and pipeline."""

from __future__ import annotations

import pytest
from geostars.validation.checkers.formulas import FormulaChecker
from geostars.validation.checkers.integrity import IntegrityChecker
from geostars.validation.checkers.maths import MathsChecker
from geostars.validation.checkers.sanity import SanityChecker
from geostars.validation.mermaid_parser import parse_mermaid
from geostars.validation.models import (
    ComponentResult,
    GroundTruth,
    GroundTruthStep,
    MermaidEdge,
    MermaidGraph,
    MermaidNode,
    Severity,
    ValidationFinding,
    ValidationPipelineResult,
    ValidationStatus,
)
from geostars.validation.utils import extract_mermaid

# -- helpers -------------------------------------------------------


def _finding(
    severity: Severity,
    component: str = "test",
    check_name: str = "check",
    message: str = "",
) -> ValidationFinding:
    status_map = {
        Severity.INFO: ValidationStatus.PASS,
        Severity.WARNING: ValidationStatus.WARN,
        Severity.CRITICAL: ValidationStatus.FAIL,
    }
    return ValidationFinding(
        component=component,
        check_name=check_name,
        status=status_map[severity],
        severity=severity,
        message=message,
    )


def _simple_graph() -> MermaidGraph:
    """A -> B -> C graph with dataset root."""
    return MermaidGraph(
        nodes=[
            MermaidNode(id="A", label="Dataset: Sentinel-2", node_type="dataset"),
            MermaidNode(id="B", label="Compute NDVI"),
            MermaidNode(id="C", label="Result"),
        ],
        edges=[
            MermaidEdge(source="A", target="B"),
            MermaidEdge(source="B", target="C"),
        ],
        raw="graph TD\nA[Dataset: Sentinel-2]-->B[Compute NDVI]-->C[Result]",
    )


# ==================================================================
# ComponentResult.from_findings
# ==================================================================


class TestFromFindings:
    def test_pass(self):
        findings = [_finding(Severity.INFO, message="ok")]
        result = ComponentResult.from_findings("test", findings)
        assert result.status == ValidationStatus.PASS
        assert result.component == "test"
        assert len(result.findings) == 1

    def test_warn(self):
        findings = [
            _finding(Severity.INFO),
            _finding(Severity.WARNING, message="hmm"),
        ]
        result = ComponentResult.from_findings("test", findings)
        assert result.status == ValidationStatus.WARN

    def test_fail(self):
        findings = [
            _finding(Severity.INFO),
            _finding(Severity.CRITICAL, message="bad"),
        ]
        result = ComponentResult.from_findings("test", findings)
        assert result.status == ValidationStatus.FAIL

    def test_with_metadata(self):
        meta = {"key": "value"}
        result = ComponentResult.from_findings(
            "test", [_finding(Severity.INFO)], metadata=meta
        )
        assert result.metadata == meta


# ==================================================================
# ComponentResult.skip
# ==================================================================


class TestSkip:
    def test_skip(self):
        result = ComponentResult.skip("formulas", reason="no graph")
        assert result.status == ValidationStatus.SKIP
        assert result.component == "formulas"
        assert result.findings == []
        assert result.metadata == {"reason": "no graph"}


# ==================================================================
# ValidationStatus.rank
# ==================================================================


class TestStatusRank:
    def test_ordering(self):
        assert ValidationStatus.PASS.rank < ValidationStatus.SKIP.rank
        assert ValidationStatus.SKIP.rank < ValidationStatus.WARN.rank
        assert ValidationStatus.WARN.rank < ValidationStatus.FAIL.rank


# ==================================================================
# ValidationPipelineResult.to_dict
# ==================================================================


class TestToDict:
    def test_structure(self):
        finding = _finding(Severity.INFO, component="integrity", message="ok")
        comp = ComponentResult(
            component="integrity",
            status=ValidationStatus.PASS,
            findings=[finding],
            corrections=["fixed X"],
        )
        result = ValidationPipelineResult(
            question_id="q1",
            question="What is NDVI?",
            components=[comp],
            corrections_applied=["fixed X"],
            overall_status=ValidationStatus.PASS,
        )
        d = result.to_dict()
        assert d["question_id"] == "q1"
        assert d["overall_status"] == "pass"
        assert len(d["components"]) == 1
        assert d["components"][0]["status"] == "pass"
        assert d["components"][0]["findings"][0]["severity"] == "info"
        assert d["corrections_applied"] == ["fixed X"]
        assert "summary" in d

    def test_details_and_metadata_serialised(self):
        finding = ValidationFinding(
            component="replication",
            check_name="ground_truth_step",
            status=ValidationStatus.PASS,
            severity=Severity.INFO,
            message="Match",
            details={"actual": 0.45, "expected": 0.44},
        )
        comp = ComponentResult(
            component="replication",
            status=ValidationStatus.PASS,
            findings=[finding],
            metadata={"extracted_results": [{"value": 0.45}]},
        )
        result = ValidationPipelineResult(
            question_id="q1",
            question="NDVI?",
            components=[comp],
            overall_status=ValidationStatus.PASS,
        )
        d = result.to_dict()
        f0 = d["components"][0]["findings"][0]
        assert f0["details"] == {
            "actual": 0.45,
            "expected": 0.44,
        }
        assert d["components"][0]["metadata"] == {
            "extracted_results": [{"value": 0.45}],
        }

    def test_graphs_serialised(self):
        graph = _simple_graph()
        result = ValidationPipelineResult(
            question_id="q1",
            question="test",
            graph=graph,
            final_graph=graph,
            components=[],
            overall_status=ValidationStatus.PASS,
        )
        d = result.to_dict()
        assert d["graphs"]["original"] == graph.raw
        assert d["graphs"]["corrected"] == graph.raw

    def test_graphs_none_when_no_graph(self):
        result = ValidationPipelineResult(
            question_id="q1",
            question="test",
            components=[],
            overall_status=ValidationStatus.SKIP,
        )
        d = result.to_dict()
        assert d["graphs"]["original"] is None
        assert d["graphs"]["corrected"] is None

    def test_correction_timeline_serialised(self):
        timeline = [
            {
                "round": 1,
                "checker": "integrity",
                "issues": "Cycle detected",
                "outcome": "fail",
            }
        ]
        result = ValidationPipelineResult(
            question_id="q1",
            question="test",
            components=[],
            overall_status=ValidationStatus.PASS,
            correction_timeline=timeline,
        )
        d = result.to_dict()
        assert d["correction_timeline"] == timeline


# ==================================================================
# IntegrityChecker
# ==================================================================


class TestIntegrityChecker:
    def test_valid_dag(self):
        result = IntegrityChecker().check(_simple_graph())
        assert result.status == ValidationStatus.PASS

    def test_empty_graph(self):
        result = IntegrityChecker().check(MermaidGraph())
        assert result.status == ValidationStatus.FAIL

    def test_cycle(self):
        graph = MermaidGraph(
            nodes=[
                MermaidNode(id="A", label="A"),
                MermaidNode(id="B", label="B"),
            ],
            edges=[
                MermaidEdge(source="A", target="B"),
                MermaidEdge(source="B", target="A"),
            ],
            raw="graph TD\nA-->B\nB-->A",
        )
        result = IntegrityChecker().check(graph)
        assert result.status == ValidationStatus.FAIL
        cycle_findings = [f for f in result.findings if f.check_name == "acyclicity"]
        assert any(f.severity == Severity.CRITICAL for f in cycle_findings)


# ==================================================================
# FormulaChecker
# ==================================================================


class TestFormulaChecker:
    def test_ndvi(self):
        graph = _simple_graph()
        result = FormulaChecker().check("What is the NDVI trend?", graph)
        index_findings = [f for f in result.findings if f.check_name == "index_known"]
        assert len(index_findings) == 1
        assert "NDVI" in index_findings[0].message

    def test_no_indices(self):
        graph = MermaidGraph(
            nodes=[
                MermaidNode(
                    id="A",
                    label="Dataset: LST",
                    node_type="dataset",
                ),
                MermaidNode(id="B", label="Compute mean"),
                MermaidNode(id="C", label="Result"),
            ],
            edges=[
                MermaidEdge(source="A", target="B"),
                MermaidEdge(source="B", target="C"),
            ],
            raw="graph TD\nA[Dataset: LST]-->B[Compute mean]-->C[Result]",
        )
        result = FormulaChecker().check("What is the mean temperature?", graph)
        no_idx = [f for f in result.findings if f.check_name == "no_indices"]
        assert len(no_idx) == 1
        assert result.status == ValidationStatus.PASS


# ==================================================================
# Mermaid parsing & extraction
# ==================================================================


class TestMermaid:
    def test_parse_basic(self):
        raw = "graph TD\n" "A[Input] --> B[Process]\n" "B --> C[Output]\n"
        graph = parse_mermaid(raw)
        assert len(graph.nodes) == 3
        assert len(graph.edges) == 2

    def test_extract_mermaid(self):
        text = "Here is the graph:\n" "```mermaid\n" "graph TD\nA-->B\n" "```\n" "Done."
        result = extract_mermaid(text)
        assert result is not None
        assert "A-->B" in result

    def test_extract_mermaid_none(self):
        assert extract_mermaid("no graph here") is None


# ==================================================================
# Pipeline with no graph -> all SKIP
# ==================================================================


class TestPipelineNoGraph:
    @pytest.mark.asyncio
    async def test_no_graph_all_skip(self):
        from geostars.validation.pipeline import (
            ValidationPipeline,
        )

        pipeline = ValidationPipeline.default(skip_replication=True)
        result = await pipeline.run(
            question_id="q1",
            question="test question",
            graph_raw=None,
        )
        for comp in result.components:
            assert comp.status == ValidationStatus.SKIP


# ==================================================================
# Truth Table (three-way classification)
# ==================================================================


class TestTruthTable:
    """Test the three-way truth table in ReplicationChecker."""

    def _run_truth_table(
        self,
        expected: float,
        gee_value: float,
        actual_value: float,
        tolerance: float = 0.1,
    ) -> tuple[list[ValidationFinding], dict]:
        """Build truth table for a single ground-truth step."""
        from geostars.validation.checkers.replication import (
            ReplicationChecker,
        )

        checker = ReplicationChecker(tolerance=tolerance)
        gt = GroundTruth(
            steps=[
                GroundTruthStep(
                    sub_question="test metric",
                    expected_answer=expected,
                    units="km2",
                )
            ]
        )
        gee_extracted = [{"value": gee_value, "unit": "km2", "context": ""}]
        response_text = f"The result is {actual_value} km2"
        findings: list[ValidationFinding] = []
        metadata: dict = {}
        checker._build_truth_table(gee_extracted, gt, response_text, findings, metadata)
        return findings, metadata

    def test_replicated_correctly(self):
        """All three values match: REP-02 / INFO."""
        findings, metadata = self._run_truth_table(
            expected=100.0, gee_value=100.0, actual_value=100.0
        )
        assert len(findings) == 1
        assert findings[0].check_name == "truth_table"
        assert findings[0].severity == Severity.INFO
        assert findings[0].status == ValidationStatus.PASS
        row = metadata["truth_table"][0]
        assert row["classification"] == "replicated_correctly"
        assert row["expected_gee_match"] is True
        assert row["expected_actual_match"] is True

    def test_failed_replicate_truth(self):
        """Actual matches expected but GEE does not: REP-06 / WARNING."""
        findings, metadata = self._run_truth_table(
            expected=100.0, gee_value=200.0, actual_value=100.0
        )
        assert len(findings) == 1
        assert findings[0].severity == Severity.WARNING
        assert findings[0].status == ValidationStatus.WARN
        row = metadata["truth_table"][0]
        assert row["classification"] == "failed_replicate_truth"
        assert row["expected_actual_match"] is True
        assert row["expected_gee_match"] is False

    def test_replicated_a_false(self):
        """GEE matches expected but actual does not: REP-05 / CRITICAL."""
        findings, metadata = self._run_truth_table(
            expected=100.0, gee_value=100.0, actual_value=200.0
        )
        assert len(findings) == 1
        assert findings[0].severity == Severity.CRITICAL
        assert findings[0].status == ValidationStatus.FAIL
        row = metadata["truth_table"][0]
        assert row["classification"] == "replicated_a_false"
        assert row["expected_gee_match"] is True
        assert row["expected_actual_match"] is False

    def test_detected_incorrect(self):
        """Both differ from expected but match each other: REP-03."""
        findings, metadata = self._run_truth_table(
            expected=100.0, gee_value=200.0, actual_value=200.0
        )
        assert len(findings) == 1
        assert findings[0].severity == Severity.CRITICAL
        assert findings[0].status == ValidationStatus.FAIL
        row = metadata["truth_table"][0]
        assert row["classification"] == "detected_incorrect"
        assert row["expected_gee_match"] is False
        assert row["expected_actual_match"] is False
        assert row["gee_actual_match"] is True

    def test_failed_replicate_false(self):
        """All three differ from each other: REP-04 / CRITICAL."""
        findings, metadata = self._run_truth_table(
            expected=100.0, gee_value=200.0, actual_value=300.0
        )
        assert len(findings) == 1
        assert findings[0].severity == Severity.CRITICAL
        assert findings[0].status == ValidationStatus.FAIL
        row = metadata["truth_table"][0]
        assert row["classification"] == "failed_replicate_false"
        assert row["expected_gee_match"] is False
        assert row["expected_actual_match"] is False
        assert row["gee_actual_match"] is False


# ==================================================================
# FactualityChecker
# ==================================================================


class TestFactualityChecker:
    @pytest.mark.asyncio
    async def test_parses_findings(self):
        """LLM returns findings; checker maps them correctly."""
        from unittest.mock import (  # noqa: E501
            MagicMock,
        )

        from geostars.validation.checkers.factuality import (
            FactualityChecker,
        )

        llm_response = (
            "```json\n"
            "{\n"
            '  "findings": [\n'
            "    {\n"
            '      "check": "code_inspection",\n'
            '      "severity": "critical",\n'
            '      "message": "Wrong band selected for NDVI"\n'
            "    },\n"
            "    {\n"
            '      "check": "weak_points",\n'
            '      "severity": "warning",\n'
            '      "message": "Hardcoded date range"\n'
            "    }\n"
            "  ]\n"
            "}\n"
            "```"
        )
        genai = MagicMock()
        genai.call.return_value = {"answer": llm_response}

        checker = FactualityChecker(genai)
        result = await checker.check(
            question="What is the NDVI trend?",
            graph=_simple_graph(),
        )

        assert result.component == "factuality"
        assert result.status == ValidationStatus.FAIL
        assert len(result.findings) == 2

        critical = [f for f in result.findings if f.severity == Severity.CRITICAL]
        assert len(critical) == 1
        assert critical[0].check_name == "code_inspection"
        assert "Wrong band" in critical[0].message

        warnings = [f for f in result.findings if f.severity == Severity.WARNING]
        assert len(warnings) == 1
        assert warnings[0].check_name == "weak_points"
        assert "Hardcoded" in warnings[0].message

    @pytest.mark.asyncio
    async def test_handles_llm_failure(self):
        """LLM raises an exception; checker returns FAIL."""
        from unittest.mock import (  # noqa: E501
            MagicMock,
        )

        from geostars.validation.checkers.factuality import (
            FactualityChecker,
        )

        genai = MagicMock()
        genai.call.side_effect = RuntimeError("LLM unavailable")

        checker = FactualityChecker(genai)
        result = await checker.check(
            question="What is the NDVI trend?",
            graph=_simple_graph(),
        )

        assert result.status == ValidationStatus.FAIL
        assert len(result.findings) == 1
        assert result.findings[0].severity == Severity.CRITICAL
        assert "LLM factuality check failed" in (result.findings[0].message)

    @pytest.mark.asyncio
    async def test_no_issues_found(self):
        """LLM returns empty findings; checker returns PASS."""
        from unittest.mock import (  # noqa: E501
            MagicMock,
        )

        from geostars.validation.checkers.factuality import (
            FactualityChecker,
        )

        llm_response = '```json\n{"findings": []}\n```'
        genai = MagicMock()
        genai.call.return_value = {"answer": llm_response}

        checker = FactualityChecker(genai)
        result = await checker.check(
            question="What is the NDVI trend?",
            graph=_simple_graph(),
        )

        assert result.status == ValidationStatus.PASS
        assert len(result.findings) == 1
        assert result.findings[0].check_name == "llm_inspection"
        assert result.findings[0].severity == Severity.INFO
        assert "No issues found" in result.findings[0].message


# ==================================================================
# GraphSensitivityChecker
# ==================================================================


class TestGraphSensitivityChecker:
    """Tests for GraphSensitivityChecker perturbation analysis."""

    def test_compute_stats_basic(self):
        from geostars.validation.checkers.sensitivity import (
            GraphSensitivityChecker,
        )

        stats = GraphSensitivityChecker._compute_stats([100.0, 110.0])
        assert stats.mean == pytest.approx(105.0)
        assert stats.variance > 0
        assert stats.cv == pytest.approx(stats.variance**0.5 / abs(stats.mean))

    def test_compute_stats_identical(self):
        from geostars.validation.checkers.sensitivity import (
            GraphSensitivityChecker,
        )

        stats = GraphSensitivityChecker._compute_stats([42.0, 42.0])
        assert stats.mean == pytest.approx(42.0)
        assert stats.variance == pytest.approx(0.0)
        assert stats.cv == pytest.approx(0.0)

    def test_compute_stats_single_value(self):
        from geostars.validation.checkers.sensitivity import (
            GraphSensitivityChecker,
        )

        stats = GraphSensitivityChecker._compute_stats([7.5])
        assert stats.mean == pytest.approx(7.5)
        assert stats.variance == 0.0
        assert stats.cv == 0.0

    def test_compute_stats_zero_mean(self):
        from geostars.validation.checkers.sensitivity import (
            GraphSensitivityChecker,
        )

        stats = GraphSensitivityChecker._compute_stats([1.0, -1.0])
        assert stats.mean == pytest.approx(0.0)
        assert stats.cv == pytest.approx(0.0)

    def test_temporal_perturbation(self):
        from geostars.validation.checkers.sensitivity import (
            GraphSensitivityChecker,
        )

        graph = MermaidGraph(
            nodes=[
                MermaidNode(id="A", label="Filter 2023-01-01"),
            ],
            edges=[],
            raw=("graph TD\n" "A[Filter 2023-01-01 to 2023-12-31]"),
        )
        result = GraphSensitivityChecker._apply_perturbation(graph, "temporal_shift")
        assert result is not None
        assert "2024-01-01" in result.raw
        assert "2024-12-31" in result.raw

    def test_spatial_perturbation(self):
        from geostars.validation.checkers.sensitivity import (
            GraphSensitivityChecker,
        )

        graph = MermaidGraph(
            nodes=[
                MermaidNode(id="A", label="AOI"),
            ],
            edges=[],
            raw=("graph TD\n" "A[AOI: 35.5000, -120.3000]"),
        )
        result = GraphSensitivityChecker._apply_perturbation(graph, "spatial_shift")
        assert result is not None
        assert "35.5000" not in result.raw
        assert "35.6000" in result.raw

    def test_threshold_perturbation(self):
        from geostars.validation.checkers.sensitivity import (
            GraphSensitivityChecker,
        )

        graph = MermaidGraph(
            nodes=[
                MermaidNode(id="A", label="Threshold"),
            ],
            edges=[],
            raw=("graph TD\n" "A[NDVI > 0.3]-->B[Result]"),
        )
        result = GraphSensitivityChecker._apply_perturbation(graph, "threshold_variation")
        assert result is not None
        assert "0.3]" not in result.raw
        assert "0.3300" in result.raw

    def test_dataset_substitution_returns_none(self):
        from geostars.validation.checkers.sensitivity import (
            GraphSensitivityChecker,
        )

        result = GraphSensitivityChecker._apply_perturbation(
            _simple_graph(), "dataset_substitution"
        )
        assert result is None

    def test_perturbation_no_dates_returns_none(self):
        from geostars.validation.checkers.sensitivity import (
            GraphSensitivityChecker,
        )

        result = GraphSensitivityChecker._apply_perturbation(
            _simple_graph(), "temporal_shift"
        )
        assert result is None

    @pytest.mark.asyncio
    async def test_within_tolerance_pass(self):
        """Perturbed values within tolerance produce PASS."""
        from unittest.mock import patch

        from geostars.validation.checkers.sensitivity import (
            GraphSensitivityChecker,
        )

        checker = GraphSensitivityChecker(tolerance=0.15)
        graph = MermaidGraph(
            nodes=[
                MermaidNode(
                    id="A",
                    label="Filter 2023-01-01",
                ),
                MermaidNode(id="B", label="Result"),
            ],
            edges=[MermaidEdge(source="A", target="B")],
            raw=("graph TD\n" "A[Filter 2023-01-01]-->B[Result]"),
        )
        with patch(
            "geostars.validation.checkers.sensitivity" ".GraphSensitivityChecker._run_agent",
            side_effect=[100.0, 105.0],
        ):
            result = await checker.check("What area?", graph)
        assert result.status != ValidationStatus.SKIP
        bounds = [f for f in result.findings if f.check_name == "bounds_check"]
        assert len(bounds) >= 1
        assert bounds[0].status == ValidationStatus.PASS

    @pytest.mark.asyncio
    async def test_outside_tolerance_warn(self):
        """Perturbed value outside tol but < 2x -> WARN."""
        from unittest.mock import patch

        from geostars.validation.checkers.sensitivity import (
            GraphSensitivityChecker,
        )

        checker = GraphSensitivityChecker(tolerance=0.10)
        graph = MermaidGraph(
            nodes=[
                MermaidNode(
                    id="A",
                    label="Filter 2023-01-01",
                ),
                MermaidNode(id="B", label="Result"),
            ],
            edges=[MermaidEdge(source="A", target="B")],
            raw=("graph TD\n" "A[Filter 2023-01-01]-->B[Result]"),
        )
        with patch(
            "geostars.validation.checkers.sensitivity" ".GraphSensitivityChecker._run_agent",
            side_effect=[100.0, 115.0],
        ):
            result = await checker.check("What area?", graph)
        bounds = [f for f in result.findings if f.check_name == "bounds_check"]
        assert len(bounds) >= 1
        assert bounds[0].status == ValidationStatus.WARN
        assert bounds[0].severity == Severity.WARNING

    @pytest.mark.asyncio
    async def test_far_outside_tolerance_critical(self):
        """Perturbed value > 2x tolerance -> CRITICAL."""
        from unittest.mock import patch

        from geostars.validation.checkers.sensitivity import (
            GraphSensitivityChecker,
        )

        checker = GraphSensitivityChecker(tolerance=0.10)
        graph = MermaidGraph(
            nodes=[
                MermaidNode(
                    id="A",
                    label="Filter 2023-01-01",
                ),
                MermaidNode(id="B", label="Result"),
            ],
            edges=[MermaidEdge(source="A", target="B")],
            raw=("graph TD\n" "A[Filter 2023-01-01]-->B[Result]"),
        )
        with patch(
            "geostars.validation.checkers.sensitivity" ".GraphSensitivityChecker._run_agent",
            side_effect=[100.0, 130.0],
        ):
            result = await checker.check("What area?", graph)
        bounds = [f for f in result.findings if f.check_name == "bounds_check"]
        assert len(bounds) >= 1
        assert bounds[0].status == ValidationStatus.FAIL
        assert bounds[0].severity == Severity.CRITICAL

    @pytest.mark.asyncio
    async def test_agent_failure_skip(self):
        """Agent returns None for all calls -> SKIP."""
        from unittest.mock import patch

        from geostars.validation.checkers.sensitivity import (
            GraphSensitivityChecker,
        )

        checker = GraphSensitivityChecker()
        graph = MermaidGraph(
            nodes=[
                MermaidNode(
                    id="A",
                    label="Filter 2023-01-01",
                ),
                MermaidNode(id="B", label="Result"),
            ],
            edges=[MermaidEdge(source="A", target="B")],
            raw=("graph TD\n" "A[Filter 2023-01-01]-->B[Result]"),
        )
        with patch(
            "geostars.validation.checkers.sensitivity" ".GraphSensitivityChecker._run_agent",
            return_value=None,
        ):
            result = await checker.check("What area?", graph)
        assert result.status == ValidationStatus.SKIP

    @pytest.mark.asyncio
    async def test_baseline_from_dict(self):
        """Baseline dict skips agent baseline call."""
        from unittest.mock import patch

        from geostars.validation.checkers.sensitivity import (
            GraphSensitivityChecker,
        )

        checker = GraphSensitivityChecker(tolerance=0.15)
        graph = MermaidGraph(
            nodes=[
                MermaidNode(
                    id="A",
                    label="Filter 2023-01-01",
                ),
                MermaidNode(id="B", label="Result"),
            ],
            edges=[MermaidEdge(source="A", target="B")],
            raw=("graph TD\n" "A[Filter 2023-01-01]-->B[Result]"),
        )
        with patch(
            "geostars.validation.checkers.sensitivity" ".GraphSensitivityChecker._run_agent",
            side_effect=[105.0],
        ):
            result = await checker.check(
                "What area?",
                graph,
                baseline_result={"value": 100.0},
            )
        assert result.status != ValidationStatus.SKIP
        pr = result.metadata["perturbation_results"]
        assert "temporal_shift" in pr
        assert pr["temporal_shift"]["baseline"] == 100.0

    @pytest.mark.asyncio
    async def test_variance_check_high_cv_warns(self):
        """High CV triggers variance_check WARNING."""
        from unittest.mock import patch

        from geostars.validation.checkers.sensitivity import (
            GraphSensitivityChecker,
        )

        checker = GraphSensitivityChecker(tolerance=0.05)
        graph = MermaidGraph(
            nodes=[
                MermaidNode(
                    id="A",
                    label="Filter 2023-01-01",
                ),
                MermaidNode(id="B", label="Result"),
            ],
            edges=[MermaidEdge(source="A", target="B")],
            raw=("graph TD\n" "A[Filter 2023-01-01]-->B[Result]"),
        )
        with patch(
            "geostars.validation.checkers.sensitivity" ".GraphSensitivityChecker._run_agent",
            side_effect=[100.0, 115.0],
        ):
            result = await checker.check("What area?", graph)
        vf = [f for f in result.findings if f.check_name == "variance_check"]
        assert len(vf) >= 1
        assert vf[0].severity == Severity.WARNING

    @pytest.mark.asyncio
    async def test_convergence_tight_clustering(self):
        """Tight clustering noted in convergence_check."""
        from unittest.mock import patch

        from geostars.validation.checkers.sensitivity import (
            GraphSensitivityChecker,
        )

        checker = GraphSensitivityChecker(tolerance=0.50)
        graph = MermaidGraph(
            nodes=[
                MermaidNode(
                    id="A",
                    label="Filter 2023-01-01",
                ),
                MermaidNode(id="B", label="Result"),
            ],
            edges=[MermaidEdge(source="A", target="B")],
            raw=("graph TD\n" "A[Filter 2023-01-01]-->B[Result]"),
        )
        with patch(
            "geostars.validation.checkers.sensitivity" ".GraphSensitivityChecker._run_agent",
            side_effect=[100.0, 101.0],
        ):
            result = await checker.check("What area?", graph)
        conv = [f for f in result.findings if f.check_name == "convergence_check"]
        assert len(conv) >= 1
        assert "cluster tightly" in conv[0].message

    @pytest.mark.asyncio
    async def test_metadata_structure(self):
        """Verify the metadata dict structure."""
        from unittest.mock import patch

        from geostars.validation.checkers.sensitivity import (
            GraphSensitivityChecker,
        )

        checker = GraphSensitivityChecker(tolerance=0.15)
        graph = MermaidGraph(
            nodes=[
                MermaidNode(
                    id="A",
                    label="Filter 2023-01-01",
                ),
                MermaidNode(id="B", label="Result"),
            ],
            edges=[MermaidEdge(source="A", target="B")],
            raw=("graph TD\n" "A[Filter 2023-01-01]-->B[Result]"),
        )
        with patch(
            "geostars.validation.checkers.sensitivity" ".GraphSensitivityChecker._run_agent",
            side_effect=[100.0, 105.0],
        ):
            result = await checker.check("What area?", graph)
        meta = result.metadata
        assert "perturbation_results" in meta
        pr = meta["perturbation_results"]
        assert "temporal_shift" in pr
        ts = pr["temporal_shift"]
        assert "baseline" in ts
        assert "perturbations" in ts
        assert "within_tolerance" in ts
        assert "variance" in ts
        assert "cv" in ts
        assert isinstance(ts["perturbations"], list)
        assert ts["perturbations"][0]["param"] == "temporal_shift"


# ==================================================================
# Span callback (on_step)
# ==================================================================


class TestSpanCallback:
    """on_step callback is invoked for each checker."""

    @pytest.mark.asyncio
    async def test_on_step_called(self):
        """on_step callback invoked for each checker."""
        from geostars.validation.pipeline import (
            ValidationPipeline,
        )

        calls: list[tuple[str, str]] = []

        def recorder(component, status):
            calls.append((component, status))

        pipeline = ValidationPipeline.default(
            skip_replication=True,
            on_step=recorder,
        )
        await pipeline.run(
            question_id="q1",
            question="test",
            graph_raw=("graph TD\n" "A[Data]-->B[Process]-->C[Out]"),
        )
        # Should have at least one "running" and one result
        # for each checker that ran.
        components_called = {c for c, s in calls if s == "running"}
        assert "integrity" in components_called

    @pytest.mark.asyncio
    async def test_on_step_not_called_without_callback(self):
        """Pipeline works fine when on_step is None."""
        from geostars.validation.pipeline import (
            ValidationPipeline,
        )

        pipeline = ValidationPipeline()
        result = await pipeline.run(
            question_id="q1",
            question="test",
            graph_raw=("graph TD\n" "A[Data]-->B[Process]-->C[Out]"),
        )
        # No error; pipeline still produces components.
        assert len(result.components) > 0


# ==================================================================
# State machine: replication -> factuality vs sensitivity
# ==================================================================


class TestStateMachine:
    """Pipeline routes to factuality or sensitivity based on
    replication outcome."""

    @pytest.mark.asyncio
    async def test_replication_fail_runs_factuality(self):
        """Path A: rep FAIL -> factuality runs, sensitivity
        skipped."""
        from unittest.mock import AsyncMock, MagicMock

        from geostars.validation.pipeline import (
            ValidationPipeline,
        )

        rep = AsyncMock()
        rep.check.return_value = ComponentResult(
            component="replication",
            status=ValidationStatus.FAIL,
            findings=[],
            metadata={"error": "agent failed"},
        )
        fact = AsyncMock()
        fact.check.return_value = ComponentResult(
            component="factuality",
            status=ValidationStatus.WARN,
            findings=[],
        )
        sens = MagicMock()

        pipeline = ValidationPipeline(
            replication=rep,
            factuality=fact,
            sensitivity=sens,
        )
        result = await pipeline.run(
            question_id="q1",
            question="test",
            graph_raw=("graph TD\nA[Data]-->B[Process]-->C[Out]"),
        )

        fact.check.assert_called_once()
        sens.check.assert_not_called()

        comp_names = [c.component for c in result.components]
        assert "factuality" in comp_names
        assert "sensitivity" in comp_names
        sens_comp = [c for c in result.components if c.component == "sensitivity"][0]
        assert sens_comp.status == ValidationStatus.SKIP

    @pytest.mark.asyncio
    async def test_replication_pass_runs_sensitivity(self):
        """Path B: rep PASS -> sensitivity runs, factuality
        skipped."""
        from unittest.mock import AsyncMock, MagicMock

        from geostars.validation.pipeline import (
            ValidationPipeline,
        )

        rep = AsyncMock()
        rep.check.return_value = ComponentResult(
            component="replication",
            status=ValidationStatus.PASS,
            findings=[],
        )
        fact = MagicMock()
        sens = AsyncMock()
        sens.check.return_value = ComponentResult(
            component="sensitivity",
            status=ValidationStatus.PASS,
            findings=[],
        )

        pipeline = ValidationPipeline(
            replication=rep,
            factuality=fact,
            sensitivity=sens,
        )
        result = await pipeline.run(
            question_id="q1",
            question="test",
            graph_raw=("graph TD\nA[Data]-->B[Process]-->C[Out]"),
        )

        sens.check.assert_called_once()
        fact.check.assert_not_called()

        fact_comp = [c for c in result.components if c.component == "factuality"][0]
        assert fact_comp.status == ValidationStatus.SKIP

    @pytest.mark.asyncio
    async def test_replication_skip_skips_both(self):
        """Replication skipped -> both factuality and
        sensitivity skipped."""
        from geostars.validation.pipeline import (
            ValidationPipeline,
        )

        pipeline = ValidationPipeline()
        result = await pipeline.run(
            question_id="q1",
            question="test",
            graph_raw=("graph TD\nA[Data]-->B[Process]-->C[Out]"),
        )

        comp_map = {c.component: c for c in result.components}
        assert comp_map["replication"].status == ValidationStatus.SKIP
        assert comp_map["factuality"].status == ValidationStatus.SKIP
        assert comp_map["sensitivity"].status == ValidationStatus.SKIP


# ==================================================================
# IntegrityChecker: type mismatch (INT-07)
# ==================================================================


class TestIntegrityTypeMismatch:
    def test_no_type_mismatch(self):
        """Correct flow: dataset -> filter -> result."""
        graph = MermaidGraph(
            nodes=[
                MermaidNode(
                    id="A",
                    label="Dataset: Sentinel-2",
                    node_type="dataset",
                ),
                MermaidNode(id="B", label="Filter by date"),
                MermaidNode(id="C", label="Export result"),
            ],
            edges=[
                MermaidEdge(source="A", target="B"),
                MermaidEdge(source="B", target="C"),
            ],
            raw="graph TD\nA-->B-->C",
        )
        checker = IntegrityChecker()
        result = checker.check(graph)
        tm = [f for f in result.findings if f.check_name == "type_mismatch"]
        assert len(tm) == 1
        assert tm[0].status == ValidationStatus.PASS

    def test_type_mismatch_detected(self):
        """Scalar (reduce) feeds into image_collection (filter)."""
        graph = MermaidGraph(
            nodes=[
                MermaidNode(
                    id="A",
                    label="Dataset: Landsat",
                    node_type="dataset",
                ),
                MermaidNode(id="B", label="Reduce region"),
                MermaidNode(id="C", label="Filter by date"),
            ],
            edges=[
                MermaidEdge(source="A", target="B"),
                MermaidEdge(source="B", target="C"),
            ],
            raw="graph TD\nA-->B-->C",
        )
        checker = IntegrityChecker()
        result = checker.check(graph)
        tm = [f for f in result.findings if f.check_name == "type_mismatch"]
        assert len(tm) == 1
        assert tm[0].severity == Severity.WARNING


# ==================================================================
# SanityChecker: scope check (SAN-01)
# ==================================================================


class TestScopeCheck:
    def test_eo_question_no_warning(self):
        """Question with EO keyword should not trigger warning."""
        from geostars.validation.checkers.sanity import (
            _EO_KEYWORDS,
        )

        q = "What is the NDVI trend for this region?"
        q_lower = q.lower()
        has_eo = any(kw in q_lower for kw in _EO_KEYWORDS)
        assert has_eo is True

    @pytest.mark.asyncio
    async def test_non_eo_question_warns(self):
        """Non-EO question should trigger scope_check warning."""
        from unittest.mock import MagicMock

        genai = MagicMock()
        genai.call.side_effect = Exception("no LLM")
        checker = SanityChecker(genai=genai)

        graph = _simple_graph()
        result = await checker.check("What is the GDP of France?", graph)
        scope = [f for f in result.findings if f.check_name == "scope_check"]
        assert len(scope) == 1
        assert scope[0].severity == Severity.WARNING


# ==================================================================
# MathsChecker
# ==================================================================


class TestMathsChecker:
    def test_correct_arithmetic(self):
        """Correct expression should PASS."""
        checker = MathsChecker()
        graph = _simple_graph()
        result = checker.check(
            question="test",
            graph=graph,
            response_text="The total is 10 + 5 = 15.",
        )
        assert result.status == ValidationStatus.PASS

    def test_incorrect_arithmetic(self):
        """Incorrect expression should produce CRITICAL."""
        checker = MathsChecker()
        graph = _simple_graph()
        result = checker.check(
            question="test",
            graph=graph,
            response_text="The total is 10 + 5 = 20.",
        )
        assert result.status == ValidationStatus.FAIL
        crit = [f for f in result.findings if f.severity == Severity.CRITICAL]
        assert len(crit) == 1
        assert crit[0].check_name == "calculation_replication"

    def test_no_expressions(self):
        """No arithmetic in text should PASS."""
        checker = MathsChecker()
        graph = _simple_graph()
        result = checker.check(
            question="test",
            graph=graph,
            response_text="There are no calculations here.",
        )
        assert result.status == ValidationStatus.PASS
