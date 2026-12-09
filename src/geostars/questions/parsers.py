"""Response parsers for LLM outputs across all pipeline stages.

Each parser extracts structured data from XML-tagged LLM responses.
"""

import re

from loguru import logger

from geostars.data import extract_xml_tag  # noqa: geostars loaded as namespace pkg

from .prompts import (
    VALID_AMBIGUITY,
    VALID_CATEGORIES,
    VALID_DOMAIN,
    VALID_REPRODUCIBILITY,
)


# ---------------------------------------------------------------------------
# Step 1: Screening
# ---------------------------------------------------------------------------
def parse_screening_response(answer: str) -> tuple[bool, str | None]:
    """Parse a screening response. Returns ``(is_suitable, skip_reason)``."""
    answer = answer.strip().upper()
    if answer.startswith("SUITABLE"):
        return True, None
    if "SKIP" in answer:
        reason = answer.split("SKIP", 1)[-1].strip(": ")
        return False, reason if reason else "No reason given"
    return False, f"Unclear response: {answer[:100]}"


# ---------------------------------------------------------------------------
# Step 1: Question generation
# ---------------------------------------------------------------------------
def parse_generation_response(answer: str) -> dict:
    """Parse the XML-tagged generation response into a dict.

    Returns a dict with ``skipped=True`` if the paper was skipped,
    otherwise a dict with question/topic/region/datasets_hint/verification/citation.
    """
    if "<SKIP>" in answer:
        reason_match = re.search(r"<SKIP>(.*?)</SKIP>", answer, re.DOTALL)
        return {
            "skipped": True,
            "skip_reason": reason_match.group(1).strip() if reason_match else "unknown",
        }

    tags = ["QUESTION", "TOPIC", "REGION", "DATASETS_HINT", "VERIFICATION", "CITATION"]
    result: dict = {"skipped": False}
    for tag in tags:
        match = re.search(rf"<{tag}>(.*?)</{tag}>", answer, re.DOTALL)
        result[tag.lower()] = match.group(1).strip() if match else None
    return result


# ---------------------------------------------------------------------------
# Step 2: Refinement sub-steps
# ---------------------------------------------------------------------------
_STEP_PATTERN = re.compile(
    r"<STEP>\s*"
    r"<SUB_QUESTION>(.*?)</SUB_QUESTION>\s*"
    r"<EXPECTED_ANSWER>(.*?)</EXPECTED_ANSWER>\s*"
    r"<UNCERTAINTY>(.*?)</UNCERTAINTY>\s*"
    r"<UNITS>(.*?)</UNITS>\s*"
    r"<PAPER_EVIDENCE>(.*?)</PAPER_EVIDENCE>\s*"
    r"</STEP>",
    re.DOTALL,
)


def parse_refinement_steps(answer: str) -> tuple[list[dict], dict]:
    """Parse the refinement response into ``(steps, final_qa)``.

    *steps* is a list of dicts with sub_question/expected_answer/uncertainty/units/paper_evidence.
    *final_qa* is a dict with question and answer keys.
    """
    steps = []
    for m in _STEP_PATTERN.finditer(answer):
        uncertainty = m.group(3).strip()
        steps.append({
            "sub_question": m.group(1).strip(),
            "expected_answer": m.group(2).strip(),
            "uncertainty": uncertainty if uncertainty != "N/A" else None,
            "units": m.group(4).strip(),
            "paper_evidence": m.group(5).strip(),
        })

    final_q_match = re.search(
        r"<FINAL_QA>\s*<QUESTION>(.*?)</QUESTION>", answer, re.DOTALL
    )
    final_a_match = re.search(
        r"<ANSWER>(.*?)</ANSWER>\s*</FINAL_QA>", answer, re.DOTALL
    )

    final_qa = {
        "question": final_q_match.group(1).strip() if final_q_match else None,
        "answer": final_a_match.group(1).strip() if final_a_match else None,
    }

    return steps, final_qa


# ---------------------------------------------------------------------------
# Step 3: Complexity classification
# ---------------------------------------------------------------------------
def parse_classification(answer: str, record_id: str = "") -> dict:
    """Parse a classification response into a validated dict.

    Returns a dict with category/reproducibility/ambiguity/domain/justification.
    Invalid values are set to ``None`` with a warning.
    """
    try:
        category = extract_xml_tag(answer, "CATEGORY").strip().lower()
    except ValueError:
        category = None
    try:
        reproducibility = extract_xml_tag(answer, "REPRODUCIBILITY").strip().lower()
    except ValueError:
        reproducibility = None
    try:
        ambiguity = extract_xml_tag(answer, "AMBIGUITY").strip().lower()
    except ValueError:
        ambiguity = None
    try:
        domain = extract_xml_tag(answer, "DOMAIN").strip().lower()
    except ValueError:
        domain = None
    try:
        justification = extract_xml_tag(answer, "JUSTIFICATION").strip()
    except ValueError:
        justification = None

    if category not in VALID_CATEGORIES:
        logger.warning(f"{record_id}: invalid category {category!r}")
        category = None
    if reproducibility not in VALID_REPRODUCIBILITY:
        logger.warning(f"{record_id}: invalid reproducibility {reproducibility!r}")
        reproducibility = None
    if ambiguity not in VALID_AMBIGUITY:
        logger.warning(f"{record_id}: invalid ambiguity {ambiguity!r}")
        ambiguity = None
    if domain not in VALID_DOMAIN:
        logger.warning(f"{record_id}: invalid domain {domain!r}")
        domain = None

    return {
        "category": category,
        "reproducibility": reproducibility,
        "ambiguity": ambiguity,
        "domain": domain,
        "justification": justification,
    }
