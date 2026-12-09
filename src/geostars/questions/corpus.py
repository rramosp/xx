"""Corpus loading, topic filtering, abstract extraction, and full-text join.

Handles the EVE-ESA extended corpus stored as parquet files.
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
from loguru import logger

from .keywords import get_keywords


def load_corpus(corpus_dir: Path) -> pd.DataFrame:
    """Load and concatenate all parquet files from *corpus_dir*.

    Searches recursively, so parquets can be at the root or in subdirectories.
    """
    files = sorted(corpus_dir.rglob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"No parquet files found in {corpus_dir}")
    corpus = pd.concat(pd.read_parquet(f) for f in files)
    logger.info(f"Corpus loaded: {corpus.shape[0]} papers from {len(files)} files")
    return corpus


def filter_by_topic(corpus: pd.DataFrame, topic: str) -> pd.DataFrame:
    """Filter the corpus to papers whose title matches the topic keywords."""
    keywords = get_keywords(topic)
    pattern = "|".join(keywords)
    title_mask = corpus["title"].str.contains(pattern, case=False, na=False)
    filtered = corpus[title_mask].copy().reset_index(drop=True)
    logger.info(
        f"{topic} papers (title match): {len(filtered)} / {len(corpus)} "
        f"= {len(filtered) / len(corpus):.2f}"
    )
    return filtered


def extract_abstract(text: str) -> str | None:
    """Extract the abstract from paper markdown text.

    Handles heading variants: ###### Abstract, ## Abstract, ### Background, etc.
    Returns the abstract string, or ``None`` if no abstract marker is found.
    """
    pattern = (
        r"#{1,6}\s*(?:Abstract|ABSTRACT|Background)\s*\n"
        r"(.*?)"
        r"(?=\n#{1,3}\s|\nKeywords:|\nFootnote\s†:|\Z)"
    )
    match = re.search(pattern, text, re.DOTALL | re.IGNORECASE)
    if match:
        abstract = match.group(1).strip()
        abstract = re.split(r"\nKeywords:", abstract)[0].strip()
        return abstract
    return None


def prepare_contexts(
    papers: pd.DataFrame, max_context_chars: int = 3000
) -> pd.DataFrame:
    """Add abstract, abstract_snipped, and context columns to *papers*.

    - ``abstract``: extracted abstract or fallback to first *max_context_chars*
    - ``abstract_snipped``: abstract truncated to *max_context_chars*
    - ``context``: title + abstract_snipped (used in prompts)
    """
    papers = papers.copy()
    papers["abstract"] = papers["text"].apply(extract_abstract)

    found = papers["abstract"].notna().sum()
    logger.info(
        f"Abstracts extracted: {found} / {len(papers)} ({found / len(papers):.1%})"
    )

    # Fallback: use first N chars of text when no abstract found
    papers["abstract"] = papers["abstract"].fillna(
        papers["text"].str[:max_context_chars]
    )
    papers["abstract_snipped"] = papers["abstract"].str[:max_context_chars]
    papers["context"] = papers["title"] + "\n" + papers["abstract_snipped"]

    return papers


def attach_full_text(
    questions: list[dict], corpus: pd.DataFrame
) -> list[dict]:
    """Join full paper text onto questions via URL matching.

    Each question dict gets a ``full_text`` key (``None`` if no match found).
    """
    url_to_text = corpus.set_index("url")["text"].to_dict()

    matched = 0
    for q in questions:
        paper_url = q["source_paper"]["url"]
        full_text = url_to_text.get(paper_url)
        if full_text:
            q["full_text"] = full_text
            matched += 1
        else:
            q["full_text"] = None
            logger.warning(f"No corpus match for {paper_url}")

    logger.info(f"Matched {matched}/{len(questions)} papers to full text")
    return questions
