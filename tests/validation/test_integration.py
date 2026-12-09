"""Integration tests for the full validation pipeline.

Covers:
- Full pipeline run with all checkers mocked.
- Component ordering and state machine paths.
- Serialisation round-trip (to_dict -> ValidationResult).
- Span callback invocation sequence.
- Existing tests still pass (handled by running the full suite).
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from geostars.validation.models import (
    ComponentResult,
    MermaidEdge,
    MermaidGraph,
    MermaidNode,
    ValidationPipelineResult,
    ValidationStatus,
)
from geostars.validation.pipeline import ValidationPipeline

# -- helpers -------------------------------------------------------

_GRAPH_RAW = "graph TD\n" "A[Dataset: Sentinel-2]-->B[Compute NDVI]-->C[Result]"


def _simple_graph() -> MermaidGraph:
    return MermaidGraph(
        nodes=[
            MermaidNode(
                id="A",
                label="Dataset: Sentinel-2",
                node_type="dataset",
            ),
            MermaidNode(id="B", label="Compute NDVI"),
            MermaidNode(id="C", label="Result"),
        ],
        edges=[
            MermaidEdge(source="A", target="B"),
            MermaidEdge(source="B", target="C"),
        ],
        raw=_GRAPH_RAW,
    )


# ==================================================================
# Full pipeline run: all checkers, all components present
# ==================================================================


class TestFullPipelineRun:
    """Run the pipeline with deterministic checkers only (no genai)
    and verify component ordering and overall status."""

    @pytest.mark.asyncio
    async def test_all_deterministic_checkers_run(self):
        """With skip_replication, only deterministic checkers run."""
        pipeline = ValidationPipeline.default(
            skip_replication=True,
        )
        result = await pipeline.run(
            question_id="int-1",
            question="What is the NDVI for this region?",
            graph_raw=_GRAPH_RAW,
        )

        comp_names = [c.component for c in result.components]

        # Integrity, sanity, compatibility, formulas must appear
        assert "integrity" in comp_names
        assert "sanity" in comp_names
        assert "compatibility" in comp_names
        assert "formulas" in comp_names
        assert "replication" in comp_names
        assert "factuality" in comp_names
        assert "sensitivity" in comp_names

        # All should be either PASS, SKIP, or WARN (no FAIL with
        # a well-formed graph and no LLM/agent calls).
        for c in result.components:
            assert c.status in {
                ValidationStatus.PASS,
                ValidationStatus.SKIP,
                ValidationStatus.WARN,
            }, f"{c.component} unexpectedly {c.status}"

    @pytest.mark.asyncio
    async def test_component_ordering(self):
        """Components appear in the expected pipeline order."""
        pipeline = ValidationPipeline.default(
            skip_replication=True,
        )
        result = await pipeline.run(
            question_id="int-2",
            question="What is the NDVI for this region?",
            graph_raw=_GRAPH_RAW,
        )

        comp_names = [c.component for c in result.components]

        # The order should be:
        # integrity, sanity, compatibility, formulas,
        # replication, factuality, sensitivity
        expected_order = [
            "integrity",
            "sanity",
            "compatibility",
            "formulas",
            "replication",
            "factuality",
            "sensitivity",
        ]
        assert comp_names == expected_order

    @pytest.mark.asyncio
    async def test_overall_status_aggregation(self):
        """Overall status reflects the worst component status."""
        pipeline = ValidationPipeline.default(
            skip_replication=True,
        )
        result = await pipeline.run(
            question_id="int-3",
            question="What is the NDVI for this region?",
            graph_raw=_GRAPH_RAW,
        )

        worst = max(
            (c.status for c in result.components),
            key=lambda s: s.rank,
        )
        assert result.overall_status == worst


# ==================================================================
# State machine paths with mocked checkers
# ==================================================================


class TestStateMachineIntegration:
    """Test the replication -> factuality/sensitivity state machine
    with all pipeline components wired up."""

    @pytest.mark.asyncio
    async def test_path_a_fail_to_factuality(self):
        """Replication FAIL: factuality runs, sensitivity is
        skipped."""
        rep = AsyncMock()
        rep.check.return_value = ComponentResult(
            component="replication",
            status=ValidationStatus.FAIL,
            findings=[],
            metadata={"error": "mismatch"},
        )
        fact = AsyncMock()
        fact.check.return_value = ComponentResult(
            component="factuality",
            status=ValidationStatus.WARN,
            findings=[],
        )
        sens = AsyncMock()
        sens.check.return_value = ComponentResult(
            component="sensitivity",
            status=ValidationStatus.PASS,
            findings=[],
        )

        pipeline = ValidationPipeline(
            integrity=None,
            replication=rep,
            factuality=fact,
            sensitivity=sens,
        )
        result = await pipeline.run(
            question_id="sm-1",
            question="test",
            graph_raw=_GRAPH_RAW,
        )

        # Factuality must have been called
        fact.check.assert_called_once()
        # Sensitivity must NOT have been called
        sens.check.assert_not_called()

        comp_map = {c.component: c for c in result.components}
        assert comp_map["sensitivity"].status == ValidationStatus.SKIP

    @pytest.mark.asyncio
    async def test_path_b_pass_to_sensitivity(self):
        """Replication PASS: sensitivity runs, factuality is
        skipped."""
        rep = AsyncMock()
        rep.check.return_value = ComponentResult(
            component="replication",
            status=ValidationStatus.PASS,
            findings=[],
        )
        fact = AsyncMock()
        sens = AsyncMock()
        sens.check.return_value = ComponentResult(
            component="sensitivity",
            status=ValidationStatus.PASS,
            findings=[],
        )

        pipeline = ValidationPipeline(
            integrity=None,
            replication=rep,
            factuality=fact,
            sensitivity=sens,
        )
        result = await pipeline.run(
            question_id="sm-2",
            question="test",
            graph_raw=_GRAPH_RAW,
        )

        sens.check.assert_called_once()
        fact.check.assert_not_called()

        comp_map = {c.component: c for c in result.components}
        assert comp_map["factuality"].status == ValidationStatus.SKIP

    @pytest.mark.asyncio
    async def test_path_skip_both(self):
        """No replication checker: both factuality and sensitivity
        are skipped."""
        pipeline = ValidationPipeline(integrity=None)
        result = await pipeline.run(
            question_id="sm-3",
            question="test",
            graph_raw=_GRAPH_RAW,
        )

        comp_map = {c.component: c for c in result.components}
        assert comp_map["replication"].status == ValidationStatus.SKIP
        assert comp_map["factuality"].status == ValidationStatus.SKIP
        assert comp_map["sensitivity"].status == ValidationStatus.SKIP


# ==================================================================
# Serialisation round-trip
# ==================================================================


class TestSerialisationRoundTrip:
    """Verify to_dict() output can construct a ValidationResult."""

    @pytest.mark.asyncio
    async def test_to_dict_round_trip(self):
        """Pipeline result serialises and deserialises without
        error."""
        from stars.state_manager import ValidationResult

        pipeline = ValidationPipeline.default(
            skip_replication=True,
        )
        result = await pipeline.run(
            question_id="rt-1",
            question="What is the NDVI trend?",
            graph_raw=_GRAPH_RAW,
        )

        data = result.to_dict()

        # Should construct without error
        vr = ValidationResult(
            task_id="task-1",
            timestamp="2025-01-01T00:00:00Z",
            question_id=data["question_id"],
            overall_status=data["overall_status"],
            components=data["components"],
            corrections=data["corrections_applied"],
            question=data["question"],
            summary=data["summary"],
            graphs=data["graphs"],
            correction_timeline=data["correction_timeline"],
        )

        assert vr.question_id == "rt-1"
        assert vr.overall_status in {
            "pass",
            "skip",
            "warn",
            "fail",
        }
        assert isinstance(vr.components, list)
        assert len(vr.components) == len(result.components)
        assert vr.graphs is not None
        assert isinstance(vr.correction_timeline, list)

    @pytest.mark.asyncio
    async def test_to_dict_keys_complete(self):
        """to_dict() output contains all expected top-level keys."""
        pipeline = ValidationPipeline.default(
            skip_replication=True,
        )
        result = await pipeline.run(
            question_id="rt-2",
            question="test",
            graph_raw=_GRAPH_RAW,
        )

        data = result.to_dict()

        expected_keys = {
            "question_id",
            "question",
            "overall_status",
            "components",
            "corrections_applied",
            "graphs",
            "correction_timeline",
            "summary",
        }
        assert set(data.keys()) == expected_keys

    @pytest.mark.asyncio
    async def test_component_dict_keys_complete(self):
        """Each component dict in to_dict() has the expected
        keys."""
        pipeline = ValidationPipeline.default(
            skip_replication=True,
        )
        result = await pipeline.run(
            question_id="rt-3",
            question="test",
            graph_raw=_GRAPH_RAW,
        )

        data = result.to_dict()

        expected_comp_keys = {
            "component",
            "status",
            "findings",
            "corrections",
            "metadata",
        }
        for comp_dict in data["components"]:
            assert set(comp_dict.keys()) == expected_comp_keys

    @pytest.mark.asyncio
    async def test_finding_dict_keys_complete(self):
        """Each finding dict has the expected keys."""
        pipeline = ValidationPipeline.default(
            skip_replication=True,
        )
        result = await pipeline.run(
            question_id="rt-4",
            question="What is the NDVI?",
            graph_raw=_GRAPH_RAW,
        )

        data = result.to_dict()

        expected_finding_keys = {
            "check_name",
            "status",
            "severity",
            "message",
            "details",
        }
        for comp_dict in data["components"]:
            for f_dict in comp_dict["findings"]:
                assert set(f_dict.keys()) == expected_finding_keys


# ==================================================================
# Span callback sequence
# ==================================================================


class TestSpanCallbackSequence:
    """Verify the on_step callback fires in the correct order."""

    @pytest.mark.asyncio
    async def test_callback_pairs(self):
        """Each active checker emits (component, 'running')
        followed by (component, <status>)."""
        calls: list[tuple[str, str]] = []

        def recorder(component: str, status: str) -> None:
            calls.append((component, status))

        pipeline = ValidationPipeline.default(
            skip_replication=True,
            on_step=recorder,
        )
        await pipeline.run(
            question_id="sp-1",
            question="What is the NDVI?",
            graph_raw=_GRAPH_RAW,
        )

        # Extract unique components that emitted
        running = [c for c, s in calls if s == "running"]
        results = [c for c, s in calls if s in {"pass", "fail", "warn", "skip"}]

        # Every component with "running" must also have a result
        for comp in running:
            assert comp in results, (
                f"{comp} emitted 'running' " f"but no result callback"
            )

        # "running" must come before the result for each
        # component
        for comp in running:
            run_idx = next(
                i for i, (c, s) in enumerate(calls) if c == comp and s == "running"
            )
            res_idx = next(
                i
                for i, (c, s) in enumerate(calls)
                if c == comp and s in {"pass", "fail", "warn", "skip"}
            )
            assert run_idx < res_idx, (
                f"{comp}: 'running' at {run_idx} " f"but result at {res_idx}"
            )

    @pytest.mark.asyncio
    async def test_integrity_always_emits(self):
        """Integrity checker always emits a callback when graph
        is provided."""
        calls: list[tuple[str, str]] = []

        pipeline = ValidationPipeline.default(
            skip_replication=True,
            on_step=lambda c, s: calls.append((c, s)),
        )
        await pipeline.run(
            question_id="sp-2",
            question="test",
            graph_raw=_GRAPH_RAW,
        )

        integrity_calls = [(c, s) for c, s in calls if c == "integrity"]
        assert len(integrity_calls) >= 2
        assert integrity_calls[0] == (
            "integrity",
            "running",
        )
        assert integrity_calls[1][1] in {
            "pass",
            "fail",
            "warn",
        }

    @pytest.mark.asyncio
    async def test_no_callbacks_without_graph(self):
        """No checker callbacks when no graph is provided."""
        calls: list[tuple[str, str]] = []

        pipeline = ValidationPipeline.default(
            skip_replication=True,
            on_step=lambda c, s: calls.append((c, s)),
        )
        await pipeline.run(
            question_id="sp-3",
            question="test",
            graph_raw=None,
        )

        # No checker should have emitted "running"
        assert not any(
            s == "running" for _, s in calls
        ), f"Unexpected callbacks: {calls}"


# ==================================================================
# No-graph pipeline
# ==================================================================


class TestNoGraphPipeline:
    """Pipeline behaviour when no Mermaid graph is provided."""

    @pytest.mark.asyncio
    async def test_all_components_skip(self):
        """All components are SKIP when no graph is given."""
        pipeline = ValidationPipeline.default(
            skip_replication=True,
        )
        result = await pipeline.run(
            question_id="ng-1",
            question="test",
            graph_raw=None,
        )

        for comp in result.components:
            assert comp.status == ValidationStatus.SKIP, (
                f"{comp.component} was {comp.status.value} " f"instead of SKIP"
            )

    @pytest.mark.asyncio
    async def test_graphs_none_in_output(self):
        """Serialised output has None graphs when no input
        graph."""
        pipeline = ValidationPipeline.default(
            skip_replication=True,
        )
        result = await pipeline.run(
            question_id="ng-2",
            question="test",
            graph_raw=None,
        )

        data = result.to_dict()
        assert data["graphs"]["original"] is None
        assert data["graphs"]["corrected"] is None
