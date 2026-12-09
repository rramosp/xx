"""Component 6: Formula verification against known spectral indices."""

from __future__ import annotations

import re

from ..models import (
    ComponentResult,
    MermaidGraph,
    Severity,
    ValidationFinding,
    ValidationStatus,
)

# Reference table (mirrors server.py:SPECTRAL_INDICES)
SPECTRAL_INDICES: dict[str, dict] = {
    "NDVI": {
        "formula": "(NIR - RED) / (NIR + RED)",
        "bands": {"NIR": "B8", "RED": "B4"},
    },
    "NDWI": {
        "formula": "(GREEN - NIR) / (GREEN + NIR)",
        "bands": {"GREEN": "B3", "NIR": "B8"},
    },
    "EVI": {
        "formula": ("2.5 * (NIR - RED) / (NIR + 6*RED - 7.5*BLUE + 1)"),
        "bands": {"NIR": "B8", "RED": "B4", "BLUE": "B2"},
    },
    "NBR": {
        "formula": "(NIR - SWIR2) / (NIR + SWIR2)",
        "bands": {"NIR": "B8", "SWIR2": "B12"},
    },
    "NDBI": {
        "formula": "(SWIR1 - NIR) / (SWIR1 + NIR)",
        "bands": {"SWIR1": "B11", "NIR": "B8"},
    },
    "SAVI": {
        "formula": "1.5 * (NIR - RED) / (NIR + RED + 0.5)",
        "bands": {"NIR": "B8", "RED": "B4"},
    },
}

# Known unit conversions
UNIT_CONVERSIONS: dict[str, dict] = {
    "kelvin_to_celsius": {
        "pattern": r"273\.15",
        "unit_hint": re.compile(r"°C|celsius|Celsius", re.I),
        "description": "Kelvin to Celsius: subtract 273.15",
    },
    "m2_to_km2": {
        "pattern": r"1e-6|1E-6|0\.000001|multiply.*pixelArea",
        "unit_hint": re.compile(r"km²|km2", re.I),
        "description": "m² to km²: multiply by 1e-6",
    },
    "reflectance_scaling": {
        "pattern": r"0\.0001",
        "unit_hint": re.compile(r"reflectance|scale", re.I),
        "description": "Reflectance scaling: multiply by 0.0001",
    },
}

# Pattern to locate an index name used as a calculation
_INDEX_NAME_RE = re.compile(
    r"\b(" + "|".join(SPECTRAL_INDICES) + r")\b",
    re.IGNORECASE,
)


class FormulaChecker:
    """Match spectral indices and unit conversions against references."""

    def check(
        self,
        question: str,
        graph: MermaidGraph,
        javascript: str | None = None,
    ) -> ComponentResult:
        findings: list[ValidationFinding] = []

        corpus = self._build_corpus(question, graph, javascript)
        self._check_indices(corpus, javascript, findings)
        self._check_units(question, corpus, findings)

        return ComponentResult.from_findings("formulas", findings)

    # -- sub-checks ------------------------------------------------

    def _check_indices(
        self,
        corpus: str,
        javascript: str | None,
        findings: list[ValidationFinding],
    ) -> None:
        found = set(_INDEX_NAME_RE.findall(corpus))
        for name in sorted(found):
            upper = name.upper()
            if upper in SPECTRAL_INDICES:
                findings.append(
                    ValidationFinding(
                        component="formulas",
                        check_name="index_known",
                        status=ValidationStatus.PASS,
                        severity=Severity.INFO,
                        message=(
                            f"Spectral index {upper} " f"matches reference table."
                        ),
                        details=SPECTRAL_INDICES[upper],
                    )
                )
                if javascript:
                    self._check_formula_pattern(upper, javascript, findings)
            else:
                findings.append(
                    ValidationFinding(
                        component="formulas",
                        check_name="index_unknown",
                        status=ValidationStatus.WARN,
                        severity=Severity.WARNING,
                        message=(f"Index '{name}' not in reference " f"table."),
                    )
                )

        if not found:
            findings.append(
                ValidationFinding(
                    component="formulas",
                    check_name="no_indices",
                    status=ValidationStatus.PASS,
                    severity=Severity.INFO,
                    message="No spectral indices detected.",
                )
            )

    @staticmethod
    def _check_formula_pattern(
        index_name: str,
        javascript: str,
        findings: list[ValidationFinding],
    ) -> None:
        """Heuristic check that JS uses the right band math."""
        ref = SPECTRAL_INDICES[index_name]
        bands_used = ref["bands"]

        # Check that the expected band identifiers appear nearby
        missing = [b for b in bands_used.values() if b not in javascript]
        if missing:
            findings.append(
                ValidationFinding(
                    component="formulas",
                    check_name="formula_bands",
                    status=ValidationStatus.WARN,
                    severity=Severity.WARNING,
                    message=(
                        f"{index_name}: expected bands "
                        f"{missing} not found in javascript."
                    ),
                    details={
                        "expected": bands_used,
                        "missing": missing,
                    },
                )
            )

    @staticmethod
    def _check_units(
        question: str,
        corpus: str,
        findings: list[ValidationFinding],
    ) -> None:
        for key, conv in UNIT_CONVERSIONS.items():
            hint_re: re.Pattern = conv["unit_hint"]  # type: ignore[assignment]
            if hint_re.search(question):
                pattern: str = conv["pattern"]  # type: ignore[assignment]
                if re.search(pattern, corpus):
                    findings.append(
                        ValidationFinding(
                            component="formulas",
                            check_name="unit_conversion",
                            status=ValidationStatus.PASS,
                            severity=Severity.INFO,
                            message=(
                                f"Unit conversion '{key}' " f"detected in pipeline."
                            ),
                        )
                    )
                else:
                    findings.append(
                        ValidationFinding(
                            component="formulas",
                            check_name="unit_conversion",
                            status=ValidationStatus.WARN,
                            severity=Severity.WARNING,
                            message=(
                                f"Question requires "
                                f"'{conv['description']}' "
                                f"but pattern not found."
                            ),
                        )
                    )

    @staticmethod
    def _build_corpus(
        question: str,
        graph: MermaidGraph,
        javascript: str | None,
    ) -> str:
        parts = [question, graph.raw]
        for n in graph.nodes:
            parts.append(n.label)
        if javascript:
            parts.append(javascript)
        return "\n".join(parts)
