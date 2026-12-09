"""CLI entry point for the question generation pipeline.

Usage::

    python -m geostars.questions generate --topic water
    python -m geostars.questions refine --topic water
    python -m geostars.questions classify --topic water
    python -m geostars.questions run-all --topic water
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from dotenv import load_dotenv


def _add_common_args(parser: argparse.ArgumentParser) -> None:
    """Add arguments shared by all subcommands."""
    parser.add_argument(
        "--topic",
        required=True,
        help="Topic: water, wildfire, landslide",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=9,
        help="Number of concurrent LLM workers (default: 9)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Override output directory",
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="geostars-questions",
        description="GeoSTARS question generation pipeline",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # --- generate ---
    gen = subparsers.add_parser(
        "generate",
        help="Step 1: Screen papers and generate questions from EVE corpus",
    )
    _add_common_args(gen)
    gen.add_argument("--corpus-dir", type=Path, default=None)
    gen.add_argument("--max-papers", type=int, default=None)
    gen.add_argument("--screen-model", default="gemini-3.1-flash-lite-preview")
    gen.add_argument("--generate-model", default="gemini-3.1-pro-preview")

    # --- refine ---
    ref = subparsers.add_parser(
        "refine",
        help="Step 2: Refine questions into numerically verifiable sub-steps",
    )
    _add_common_args(ref)
    ref.add_argument("--corpus-dir", type=Path, default=None)
    ref.add_argument("--refine-model", default="gemini-3.1-pro-preview")
    ref.add_argument("--question-version", type=int, default=4)

    # --- classify ---
    cls = subparsers.add_parser(
        "classify",
        help="Step 3: Classify question complexity",
    )
    _add_common_args(cls)
    cls.add_argument("--classify-model", default="gemini-3.1-pro-preview")
    cls.add_argument("--question-version", type=int, default=4)
    cls.add_argument("--complexity-version", type=int, default=1)
    cls.add_argument(
        "--skip-sub-questions",
        action="store_true",
        help="Skip per-sub-step classification",
    )

    # --- run-all ---
    run_all = subparsers.add_parser(
        "run-all",
        help="Run all three steps sequentially",
    )
    _add_common_args(run_all)
    run_all.add_argument("--corpus-dir", type=Path, default=None)
    run_all.add_argument("--max-papers", type=int, default=None)
    run_all.add_argument("--screen-model", default="gemini-3.1-flash-lite-preview")
    run_all.add_argument("--generate-model", default="gemini-3.1-pro-preview")
    run_all.add_argument("--refine-model", default="gemini-3.1-pro-preview")
    run_all.add_argument("--classify-model", default="gemini-3.1-pro-preview")
    run_all.add_argument("--question-version", type=int, default=4)
    run_all.add_argument("--complexity-version", type=int, default=1)
    run_all.add_argument(
        "--skip-sub-questions",
        action="store_true",
        help="Skip per-sub-step classification",
    )

    return parser


def _common_overrides(args: argparse.Namespace) -> dict:
    """Extract common config overrides from parsed CLI args."""
    overrides: dict = {"max_workers": args.workers}
    if args.output_dir is not None:
        overrides["output_dir"] = args.output_dir
    return overrides


def main() -> None:
    """CLI entry point."""
    load_dotenv()

    parser = _build_parser()
    args = parser.parse_args()

    from .config import ClassifyConfig, GenerateConfig, RefineConfig

    overrides = _common_overrides(args)

    if args.command == "generate":
        config = GenerateConfig.from_topic(
            args.topic,
            model_screen=args.screen_model,
            model_generate=args.generate_model,
            max_papers=args.max_papers,
            **({"corpus_dir": args.corpus_dir} if args.corpus_dir else {}),
            **overrides,
        )
        from .generate import generate_questions

        generate_questions(config)

    elif args.command == "refine":
        config = RefineConfig.from_topic(
            args.topic,
            model=args.refine_model,
            question_version=args.question_version,
            **({"corpus_dir": args.corpus_dir} if args.corpus_dir else {}),
            **overrides,
        )
        from .refine import refine_questions

        refine_questions(config)

    elif args.command == "classify":
        config = ClassifyConfig.from_topic(
            args.topic,
            model=args.classify_model,
            question_version=args.question_version,
            complexity_version=args.complexity_version,
            classify_sub_questions=not args.skip_sub_questions,
            **overrides,
        )
        from .classify import classify_questions, classify_sub_questions

        classify_questions(config)
        if config.classify_sub_questions:
            classify_sub_questions(config)

    elif args.command == "run-all":
        # Step 1: Generate
        gen_config = GenerateConfig.from_topic(
            args.topic,
            model_screen=args.screen_model,
            model_generate=args.generate_model,
            max_papers=args.max_papers,
            **({"corpus_dir": args.corpus_dir} if args.corpus_dir else {}),
            **overrides,
        )
        from .generate import generate_questions

        generate_questions(gen_config)

        # Step 2: Refine
        ref_config = RefineConfig.from_topic(
            args.topic,
            model=args.refine_model,
            question_version=args.question_version,
            **({"corpus_dir": args.corpus_dir} if args.corpus_dir else {}),
            **overrides,
        )
        from .refine import refine_questions

        refine_questions(ref_config)

        # Step 3: Classify
        cls_config = ClassifyConfig.from_topic(
            args.topic,
            model=args.classify_model,
            question_version=args.question_version,
            complexity_version=args.complexity_version,
            classify_sub_questions=not args.skip_sub_questions,
            **overrides,
        )
        from .classify import classify_questions, classify_sub_questions

        classify_questions(cls_config)
        if cls_config.classify_sub_questions:
            classify_sub_questions(cls_config)
