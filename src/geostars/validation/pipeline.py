"""Validation pipeline orchestrator."""

from __future__ import annotations

import asyncio
from typing import Any, Callable

from geostars.data import extract_tag
from loguru import logger

from .checkers import (
    CompatibilityChecker,
    FactualityChecker,
    FormulaChecker,
    IntegrityChecker,
    ReplicationChecker,
    SanityChecker,
    GraphSensitivityChecker,
)
from .mermaid_parser import parse_mermaid
from .models import (
    ComponentResult,
    GroundTruth,
    MermaidGraph,
    Severity,
    ValidationPipelineResult,
    ValidationStatus,
)

_FIX_PROMPT = """\
You are an expert at Mermaid graph syntax.

The following Mermaid DAG has structural issues:
{issues}

**Graph**
```mermaid
{graph}
```

Fix the graph so that it is a valid, connected, acyclic DAG.
Return only the corrected Mermaid graph inside a
```mermaid``` code fence.
"""


class ValidationPipeline:
    """Run validation components on a question + graph."""

    def __init__(
        self,
        *,
        integrity: IntegrityChecker | None = None,
        sanity: SanityChecker | None = None,
        compatibility: CompatibilityChecker | None = None,
        formulas: FormulaChecker | None = None,
        replication: ReplicationChecker | None = None,
        sensitivity: GraphSensitivityChecker | None = None,
        factuality: FactualityChecker | None = None,
        genai: Any = None,
        max_correction_rounds: int = 2,
        on_step: Callable[[str, str], None] | None = None,
    ):
        self._integrity = integrity
        self._sanity = sanity
        self._compatibility = compatibility
        self._formulas = formulas
        self._replication = replication
        self._sensitivity = sensitivity
        self._factuality = factuality
        self.genai = genai
        self.max_correction_rounds = max_correction_rounds
        self._on_step = on_step

    @classmethod
    def default(
        cls,
        genai: Any = None,
        gee_metadata_fn: Any = None,
        gee_availability_fn: Any = None,
        tolerance: float = 0.1,
        max_correction_rounds: int = 2,
        skip_replication: bool = False,
        on_step: Callable[[str, str], None] | None = None,
    ) -> ValidationPipeline:
        """Create pipeline with the default checker set."""
        return cls(
            integrity=IntegrityChecker(),
            sanity=(
                SanityChecker(
                    genai,
                    gee_metadata_fn=gee_metadata_fn,
                    gee_availability_fn=gee_availability_fn,
                )
                if genai
                else None
            ),
            compatibility=(CompatibilityChecker(genai) if genai else None),
            formulas=FormulaChecker(),
            replication=(
                None if skip_replication else ReplicationChecker(tolerance=tolerance)
            ),
            sensitivity=GraphSensitivityChecker(),
            factuality=(FactualityChecker(genai) if genai else None),
            genai=genai,
            max_correction_rounds=max_correction_rounds,
            on_step=on_step,
        )

    def _emit(self, component: str, status: str) -> None:
        """Notify the on_step callback, if registered."""
        if self._on_step:
            self._on_step(component, status)

    async def run(
        self,
        question_id: str,
        question: str,
        graph_raw: str | None = None,
        javascript: str | None = None,
        ground_truth: GroundTruth | None = None,
        response_text: str | None = None,
    ) -> ValidationPipelineResult:
        components: list[ComponentResult] = []
        corrections: list[str] = []
        graph: MermaidGraph | None = None

        # Parse graph
        if graph_raw:
            graph = parse_mermaid(graph_raw)
        else:
            components.append(ComponentResult.skip("integrity", "no graph provided"))

        correction_timeline: list[dict] = []

        # 1. Integrity check (with correction loop)
        if graph is not None and self._integrity is not None:
            self._emit("integrity", "running")
            integrity_result, graph, new_corrections = await self._run_integrity(
                graph, correction_timeline
            )
            self._emit("integrity", integrity_result.status.value)
            components.append(integrity_result)
            corrections.extend(new_corrections)
        elif graph is not None:
            components.append(ComponentResult.skip("integrity"))

        # 2. Sanity check
        if graph is not None and self._sanity:
            self._emit("sanity", "running")
            sanity_result = await self._sanity.check(question, graph)
            self._emit("sanity", sanity_result.status.value)
        else:
            sanity_result = ComponentResult.skip("sanity")
        components.append(sanity_result)

        # 3. Compatibility check
        if graph is not None and self._compatibility:
            self._emit("compatibility", "running")
            compat_result = await self._compatibility.check(
                question,
                graph,
                sanity_metadata=sanity_result.metadata,
            )
            self._emit("compatibility", compat_result.status.value)
            components.append(compat_result)
        else:
            components.append(ComponentResult.skip("compatibility"))

        # 4. Formula check
        if graph is not None and self._formulas is not None:
            self._emit("formulas", "running")
            formula_result = self._formulas.check(question, graph, javascript)
            self._emit("formulas", formula_result.status.value)
            components.append(formula_result)
        else:
            components.append(ComponentResult.skip("formulas"))

        # 5. Replication check
        if graph is not None and self._replication is not None:
            self._emit("replication", "running")
            rep_result = await self._replication.check(
                question,
                graph,
                ground_truth,
                response_text=response_text,
            )
            self._emit("replication", rep_result.status.value)
            components.append(rep_result)
        else:
            rep_result = ComponentResult.skip("replication")
            components.append(rep_result)

        # 6. State machine: factuality vs sensitivity
        if rep_result.status == ValidationStatus.FAIL:
            # Path A: replication failed -> factuality
            if self._factuality:
                self._emit("factuality", "running")
                fact_result = await self._factuality.check(
                    question,
                    graph,
                    replication_metadata=rep_result.metadata,
                )
                self._emit("factuality", fact_result.status.value)
                components.append(fact_result)
            else:
                components.append(ComponentResult.skip("factuality"))
            components.append(ComponentResult.skip("sensitivity"))
        elif rep_result.status == ValidationStatus.PASS:
            # Path B: replication passed -> sensitivity
            components.append(ComponentResult.skip("factuality"))
            if graph is not None and self._sensitivity is not None:
                self._emit("sensitivity", "running")
                sens_result = await self._sensitivity.check(question, graph)
                self._emit("sensitivity", sens_result.status.value)
                components.append(sens_result)
            else:
                components.append(ComponentResult.skip("sensitivity"))
        else:
            # Replication skipped or warned
            components.append(ComponentResult.skip("factuality"))
            components.append(ComponentResult.skip("sensitivity"))

        # Aggregate
        overall = max(
            (c.status for c in components),
            key=lambda s: s.rank,
        )

        return ValidationPipelineResult(
            question_id=question_id,
            question=question,
            graph=parse_mermaid(graph_raw) if graph_raw else None,
            components=components,
            corrections_applied=corrections,
            final_graph=graph,
            overall_status=overall,
            correction_timeline=correction_timeline,
        )

    # -- integrity with correction loop ----------------------------

    async def _run_integrity(
        self,
        graph: MermaidGraph,
        timeline: list[dict] | None = None,
    ) -> tuple[ComponentResult, MermaidGraph, list[str]]:
        corrections: list[str] = []
        assert self._integrity is not None  # guarded by caller

        for attempt in range(self.max_correction_rounds + 1):
            result = self._integrity.check(graph)

            if result.status != ValidationStatus.FAIL:
                if timeline is not None:
                    timeline.append(
                        {
                            "round": attempt + 1,
                            "checker": "integrity",
                            "issues": "",
                            "outcome": result.status.value,
                        }
                    )
                return result, graph, corrections

            if attempt >= self.max_correction_rounds:
                return result, graph, corrections

            # Attempt LLM correction
            if not self.genai:
                return result, graph, corrections

            issues = "; ".join(
                f.message for f in result.findings if f.severity == Severity.CRITICAL
            )
            logger.info(f"Integrity attempt {attempt + 1}: " f"correcting: {issues}")

            fixed_graph = await self._correct_graph(graph, issues)
            if fixed_graph is None:
                return result, graph, corrections

            corrections.append(f"Round {attempt + 1}: {issues}")
            result.corrections.append(issues)
            graph = fixed_graph

            if timeline is not None:
                timeline.append(
                    {
                        "round": attempt + 1,
                        "checker": "integrity",
                        "issues": issues,
                        "outcome": result.status.value,
                    }
                )

        return result, graph, corrections  # type: ignore[possibly-undefined]

    async def _correct_graph(
        self,
        graph: MermaidGraph,
        issues: str,
    ) -> MermaidGraph | None:
        prompt = _FIX_PROMPT.format(issues=issues, graph=graph.raw)
        try:
            resp = await asyncio.to_thread(self.genai.call, prompt)
            fixed_raw = extract_tag(resp["answer"], "mermaid")
            return parse_mermaid(fixed_raw)
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"Graph correction failed: {exc}")
            return None
