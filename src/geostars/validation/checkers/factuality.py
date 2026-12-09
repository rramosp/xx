"""Component 7: Factuality analysis via LLM code inspection."""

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

_FACTUALITY_PROMPT = """\
You are a senior Earth Observation engineer reviewing a GEE processing
pipeline for logical correctness and robustness.

**Question**
{question}

**Execution graph (Mermaid)**
{graph}

{code_section}

{replication_section}

**Inspect the pipeline for the following and respond with a JSON object
inside a ```json``` code fence:**

1. **Code logical errors** (FAC-01) -- wrong filter predicates,
   incorrect reduce operations, off-by-one errors, wrong band
   selection, incorrect date formatting, mismatched spatial/temporal
   ranges.
2. **Weak points** (FAC-02) -- hardcoded values that should be
   parameterised, missing error handling, fragile date parsing,
   assumptions about data availability, silent failures.

Return:
```json
{{
  "findings": [
    {{
      "check": "code_inspection" | "weak_points",
      "severity": "info" | "warning" | "critical",
      "message": "<explanation>"
    }}
  ]
}}
```

Be concise.  Only flag genuine issues.
"""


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


class FactualityChecker:
    """Inspect GEE code for logical errors and weak points."""

    def __init__(self, genai: Any):
        self.genai = genai

    async def check(
        self,
        question: str,
        graph: MermaidGraph,
        javascript: str | None = None,
        replication_metadata: dict[str, Any] | None = None,
    ) -> ComponentResult:
        """Run factuality analysis on the execution graph."""
        findings: list[ValidationFinding] = []

        code_section = ""
        if javascript:
            code_section = (
                "**Generated JavaScript code**\n" f"```javascript\n{javascript}\n```"
            )

        replication_section = ""
        if replication_metadata:
            replication_section = "**Replication metadata**\n" + json.dumps(
                replication_metadata, indent=2
            )

        prompt = _FACTUALITY_PROMPT.format(
            question=question,
            graph=graph.raw,
            code_section=code_section,
            replication_section=replication_section,
        )

        try:
            resp = await asyncio.to_thread(self.genai.call, prompt)
            raw_json = extract_tag(resp["answer"], "json")
            data = json.loads(raw_json)
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"Factuality assessment failed: {exc}")
            findings.append(
                ValidationFinding(
                    component="factuality",
                    check_name="llm_inspection",
                    status=ValidationStatus.FAIL,
                    severity=Severity.CRITICAL,
                    message=(f"LLM factuality check failed: {exc}"),
                )
            )
            return ComponentResult(
                component="factuality",
                status=ValidationStatus.FAIL,
                findings=findings,
            )

        for item in data.get("findings", []):
            sev_str = item.get("severity", "info").lower()
            severity = _SEVERITY_MAP.get(sev_str, Severity.INFO)
            status = _STATUS_MAP.get(sev_str, ValidationStatus.PASS)
            findings.append(
                ValidationFinding(
                    component="factuality",
                    check_name=item.get("check", "llm_inspection"),
                    status=status,
                    severity=severity,
                    message=item.get("message", ""),
                )
            )

        if not findings:
            findings.append(
                ValidationFinding(
                    component="factuality",
                    check_name="llm_inspection",
                    status=ValidationStatus.PASS,
                    severity=Severity.INFO,
                    message="No issues found.",
                )
            )

        return ComponentResult.from_findings("factuality", findings)
