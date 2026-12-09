"""Pipeline configuration dataclasses.

Each pipeline stage has its own config inheriting from ``CommonConfig``.
Use the ``from_topic`` factory to get sensible defaults.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Self

def _package_root() -> Path:
    """Resolve the project root (parent of src/)."""
    return Path(__file__).resolve().parent.parent.parent.parent


def _default_corpus_dir() -> Path:
    return _package_root() / "datasets" / "eve" / "corpus"


@dataclass
class CommonConfig:
    """Fields shared by all pipeline stages."""

    topic: str
    output_dir: Path = field(default=Path("."))
    max_workers: int = 9

    @classmethod
    def from_topic(cls, topic: str, **overrides) -> Self:
        """Build a config with sensible defaults derived from *topic*."""
        defaults = {
            "topic": topic,
            "output_dir": _package_root() / "datasets" / "eve" / f"{topic}_questions",
        }
        defaults.update(overrides)
        return cls(**defaults)


@dataclass
class GenerateConfig(CommonConfig):
    """Configuration for the question generation stage (step 1)."""

    corpus_dir: Path = field(default_factory=_default_corpus_dir)
    model_screen: str = "gemini-3.1-flash-lite-preview"
    model_generate: str = "gemini-3.1-pro-preview"
    max_context_chars: int = 3000
    max_papers: int | None = None


@dataclass
class RefineConfig(CommonConfig):
    """Configuration for the question refinement stage (step 2)."""

    corpus_dir: Path = field(default_factory=_default_corpus_dir)
    model: str = "gemini-3.1-pro-preview"
    question_version: int = 4


@dataclass
class ClassifyConfig(CommonConfig):
    """Configuration for the complexity classification stage (step 3)."""

    model: str = "gemini-3.1-pro-preview"
    question_version: int = 4
    complexity_version: int = 1
    classify_sub_questions: bool = True
