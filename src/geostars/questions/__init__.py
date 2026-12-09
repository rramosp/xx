"""GeoSTARS question generation pipeline.

Generates, refines, and classifies Earth observation questions
from the EVE-ESA corpus.

Usage::

    # Programmatic
    from geostars.questions import GenerateConfig, generate_questions
    config = GenerateConfig.from_topic("water")
    results = generate_questions(config)

    # CLI
    python -m geostars.questions generate --topic water
"""

from .classify import classify_questions, classify_sub_questions
from .config import ClassifyConfig, CommonConfig, GenerateConfig, RefineConfig
from .generate import generate_questions
from .keywords import available_topics, get_keywords
from .refine import refine_questions

__all__ = [
    "ClassifyConfig",
    "CommonConfig",
    "GenerateConfig",
    "RefineConfig",
    "available_topics",
    "classify_questions",
    "classify_sub_questions",
    "generate_questions",
    "get_keywords",
    "refine_questions",
]
