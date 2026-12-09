"""Component 1: Sanity checks via LLM extraction + GEE verification."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Awaitable, Callable

from geostars.data import extract_tag
from loguru import logger

from ..models import (
    ComponentResult,
    MermaidGraph,
    Severity,
    ValidationFinding,
    ValidationStatus,
)

_EXTRACTION_PROMPT = """\
You are an expert data scientist specialised in Google Earth Engine.

**Context**

Question:
<QUESTION>
{question}
</QUESTION>

Execution graph:
<GRAPH>
{graph}
</GRAPH>

**Task**

Extract the GEE datasets, time periods, and areas of interest
required to answer the question.

Return a JSON list inside a ```json``` code fence. Each element:
{{
  "dataset": "GEE dataset ID (slash-separated)",
  "date_periods": [{{"from": "YYYY-MM-DD", "to": "YYYY-MM-DD"}}],
  "aois": [{{"north_west": [lon, lat], "south_east": [lon, lat]}}],
  "bands": ["band1", "band2"]
}}

Include all datasets referenced in the graph.
"""


_EO_KEYWORDS = [
    "satellite",
    "imagery",
    "ndvi",
    "remote sensing",
    "earth observation",
    "landsat",
    "sentinel",
    "modis",
    "gee",
    "google earth engine",
    "land cover",
    "land use",
    "vegetation",
    "temperature",
    "precipitation",
    "elevation",
    "dem",
    "sar",
    "radar",
    "spectral",
    "reflectance",
    "radiance",
    "albedo",
]


class SanityChecker:
    """Validate dataset/period/location references via Gemini + GEE."""

    def __init__(
        self,
        genai: Any,
        gee_metadata_fn: Callable[..., Awaitable[dict]] | None = None,
        gee_availability_fn: Callable[..., Awaitable[dict]] | None = None,
    ):
        self.genai = genai
        self.gee_metadata_fn = gee_metadata_fn
        self.gee_availability_fn = gee_availability_fn

    async def check(
        self,
        question: str,
        graph: MermaidGraph,
    ) -> ComponentResult:
        findings: list[ValidationFinding] = []
        metadata: dict[str, Any] = {}

        # Step 0: scope check (keyword-based)
        q_lower = question.lower()
        if not any(kw in q_lower for kw in _EO_KEYWORDS):
            findings.append(
                ValidationFinding(
                    component="sanity",
                    check_name="scope_check",
                    status=ValidationStatus.WARN,
                    severity=Severity.WARNING,
                    message=("Question may be outside " "Earth Observation domain."),
                )
            )

        # Step 1: LLM extraction
        extractions = await self._extract(question, graph, findings)
        metadata["extractions"] = extractions

        if not extractions:
            return ComponentResult(
                component="sanity",
                status=ValidationStatus.FAIL,
                findings=findings,
                metadata=metadata,
            )

        # Step 2: GEE verification
        for entry in extractions:
            ds = entry.get("dataset", "unknown")
            await self._verify_dataset(ds, entry, findings)
            await self._verify_availability(ds, entry, findings)

        return ComponentResult.from_findings("sanity", findings, metadata)

    # -- LLM extraction -------------------------------------------

    async def _extract(
        self,
        question: str,
        graph: MermaidGraph,
        findings: list[ValidationFinding],
    ) -> list[dict]:
        prompt = _EXTRACTION_PROMPT.format(question=question, graph=graph.raw)
        try:
            resp = await asyncio.to_thread(self.genai.call, prompt)
            raw_json = extract_tag(resp["answer"], "json")
            data = json.loads(raw_json)
            findings.append(
                ValidationFinding(
                    component="sanity",
                    check_name="extraction",
                    status=ValidationStatus.PASS,
                    severity=Severity.INFO,
                    message=(
                        f"Extracted {len(data)} dataset "
                        f"reference(s) from question/graph."
                    ),
                )
            )
            return data  # type: ignore[no-any-return]
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"Sanity extraction failed: {exc}")
            findings.append(
                ValidationFinding(
                    component="sanity",
                    check_name="extraction",
                    status=ValidationStatus.FAIL,
                    severity=Severity.CRITICAL,
                    message=f"LLM extraction failed: {exc}",
                )
            )
            return []

    # -- GEE verification -----------------------------------------

    async def _verify_dataset(
        self,
        dataset_id: str,
        entry: dict,
        findings: list[ValidationFinding],
    ) -> None:
        if self.gee_metadata_fn is None:
            findings.append(
                ValidationFinding(
                    component="sanity",
                    check_name="dataset_exists",
                    status=ValidationStatus.SKIP,
                    severity=Severity.INFO,
                    message=(
                        f"Skipped metadata check for "
                        f"'{dataset_id}' (no GEE function)."
                    ),
                )
            )
            return

        try:
            catalog_id = dataset_id.replace("/", "_")
            meta = await self.gee_metadata_fn(catalog_id)
            findings.append(
                ValidationFinding(
                    component="sanity",
                    check_name="dataset_exists",
                    status=ValidationStatus.PASS,
                    severity=Severity.INFO,
                    message=f"Dataset '{dataset_id}' found.",
                    details=(
                        {"metadata_keys": list(meta.keys())}
                        if isinstance(meta, dict)
                        else None
                    ),
                )
            )
            # Band validation
            req_bands = entry.get("bands", [])
            if req_bands and isinstance(meta, dict):
                avail: set[str] = set()
                for b in meta.get("bands", []):
                    if isinstance(b, dict):
                        avail.add(b.get("name", b.get("id", "")))
                    elif isinstance(b, str):
                        avail.add(b)
                missing = [b for b in req_bands if b not in avail]
                if missing:
                    findings.append(
                        ValidationFinding(
                            component="sanity",
                            check_name="bands_valid",
                            status=ValidationStatus.WARN,
                            severity=Severity.WARNING,
                            message=(
                                f"Bands {missing} not found "
                                f"in '{dataset_id}' metadata."
                            ),
                        )
                    )
        except Exception as exc:  # noqa: BLE001
            findings.append(
                ValidationFinding(
                    component="sanity",
                    check_name="dataset_exists",
                    status=ValidationStatus.FAIL,
                    severity=Severity.CRITICAL,
                    message=(f"Dataset '{dataset_id}' not found " f"or error: {exc}"),
                )
            )

    async def _verify_availability(
        self,
        dataset_id: str,
        entry: dict,
        findings: list[ValidationFinding],
    ) -> None:
        if self.gee_availability_fn is None:
            findings.append(
                ValidationFinding(
                    component="sanity",
                    check_name="imagery_available",
                    status=ValidationStatus.SKIP,
                    severity=Severity.INFO,
                    message=(
                        f"Skipped availability check for "
                        f"'{dataset_id}' (no GEE function)."
                    ),
                )
            )
            return

        for period in entry.get("date_periods", []):
            start = period.get("from", "")
            end = period.get("to", "")
            if not start or not end:
                continue
            try:
                result = await self.gee_availability_fn(
                    dataset_id=dataset_id,
                    start_date=start,
                    end_date=end,
                )
                count = result.get("image_count", 0) if isinstance(result, dict) else 0
                if count == 0:
                    findings.append(
                        ValidationFinding(
                            component="sanity",
                            check_name="imagery_available",
                            status=ValidationStatus.WARN,
                            severity=Severity.WARNING,
                            message=(
                                f"No imagery for "
                                f"'{dataset_id}' "
                                f"{start} to {end}."
                            ),
                        )
                    )
                else:
                    findings.append(
                        ValidationFinding(
                            component="sanity",
                            check_name="imagery_available",
                            status=ValidationStatus.PASS,
                            severity=Severity.INFO,
                            message=(
                                f"'{dataset_id}': {count} "
                                f"image(s) for "
                                f"{start} to {end}."
                            ),
                        )
                    )
            except Exception as exc:  # noqa: BLE001
                findings.append(
                    ValidationFinding(
                        component="sanity",
                        check_name="imagery_available",
                        status=ValidationStatus.WARN,
                        severity=Severity.WARNING,
                        message=(
                            f"Availability check failed " f"for '{dataset_id}': {exc}"
                        ),
                    )
                )
