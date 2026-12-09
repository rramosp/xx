"""Component 3: Semantic compatibility via LLM assessment."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from geostars.data import extract_tag
from loguru import logger

from ..models import (
    ComponentResult,
    MermaidGraph,
    Severity,
    ValidationFinding,
    ValidationStatus,
)

_ASSESSMENT_PROMPT = """\
You are a senior Earth Observation scientist reviewing a GEE
processing pipeline for scientific coherence.

**Question**
{question}

**Execution graph (Mermaid)**
{graph}

{metadata_section}

**Evaluate the following and respond with a JSON object inside a
```json``` code fence:**

1. Are the datasets scientifically appropriate for the question?
2. Are the operations in the graph logically ordered?
3. Are there missing steps that would be required?
4. Are there domain-specific concerns (wrong bands, inappropriate
   resolution, temporal mismatch)?

Return:
```json
{{
  "status": "pass" | "warn" | "fail",
  "findings": [
    {{
      "check": "<short_name>",
      "severity": "info" | "warning" | "critical",
      "message": "<explanation>"
    }}
  ]
}}
```

Be concise.  Only flag genuine scientific issues.
"""


class CompatibilityChecker:
    """Single-LLM-call scientific coherence assessment."""

    def __init__(self, genai: Any):
        self.genai = genai

    async def check(
        self,
        question: str,
        graph: MermaidGraph,
        sanity_metadata: dict[str, Any] | None = None,
    ) -> ComponentResult:
        findings: list[ValidationFinding] = []

        meta_section = ""
        if sanity_metadata and "extractions" in sanity_metadata:
            meta_section = "**Extracted dataset metadata**\n" + json.dumps(
                sanity_metadata["extractions"], indent=2
            )

        prompt = _ASSESSMENT_PROMPT.format(
            question=question,
            graph=graph.raw,
            metadata_section=meta_section,
        )

        try:
            resp = await asyncio.to_thread(self.genai.call, prompt)
            raw_json = extract_tag(resp["answer"], "json")
            data = json.loads(raw_json)
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"Compatibility assessment failed: {exc}")
            findings.append(
                ValidationFinding(
                    component="compatibility",
                    check_name="llm_assessment",
                    status=ValidationStatus.FAIL,
                    severity=Severity.CRITICAL,
                    message=(f"LLM compatibility check failed: " f"{exc}"),
                )
            )
            return ComponentResult(
                component="compatibility",
                status=ValidationStatus.FAIL,
                findings=findings,
            )

        # Map LLM response into findings
        _SEVERITY_MAP = {
            "info": Severity.INFO,
            "warning": Severity.WARNING,
            "critical": Severity.CRITICAL,
        }
        _STATUS_MAP = {
            "info": ValidationStatus.PASS,
            "warning": ValidationStatus.WARN,
            "critical": ValidationStatus.FAIL,
        }

        for item in data.get("findings", []):
            sev_str = item.get("severity", "info").lower()
            severity = _SEVERITY_MAP.get(sev_str, Severity.INFO)
            status = _STATUS_MAP.get(sev_str, ValidationStatus.PASS)
            findings.append(
                ValidationFinding(
                    component="compatibility",
                    check_name=item.get("check", "llm_assessment"),
                    status=status,
                    severity=severity,
                    message=item.get("message", ""),
                )
            )

        if not findings:
            findings.append(
                ValidationFinding(
                    component="compatibility",
                    check_name="llm_assessment",
                    status=ValidationStatus.PASS,
                    severity=Severity.INFO,
                    message="No issues found.",
                )
            )

        return ComponentResult.from_findings("compatibility", findings)
