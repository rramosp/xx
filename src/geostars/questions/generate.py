"""Step 1: Screen papers and generate Earth observation questions.

Two-stage LLM approach:
- Flash model for cheap screening (filter out irrelevant papers)
- Pro model for quality question generation
"""

from __future__ import annotations

import json
from pathlib import Path

from loguru import logger

from geostars.genai import Gemini

from .config import GenerateConfig
from .corpus import filter_by_topic, load_corpus, prepare_contexts
from .parsers import parse_generation_response, parse_screening_response
from .prompts import build_generation_prompt, build_screening_prompt
from .runner import load_json, load_jsonl, save_json, save_jsonl


def generate_questions(config: GenerateConfig) -> list[dict]:
    """Run the full question generation pipeline.

    1. Load corpus and filter by topic
    2. Prepare contexts (abstracts)
    3. Screen with Flash, generate with Pro
    4. Save and export results

    Returns the full results list.
    """
    from .runner import run_concurrent

    # Load and prepare corpus
    corpus = load_corpus(config.corpus_dir)
    papers = filter_by_topic(corpus, config.topic)
    papers = prepare_contexts(papers, config.max_context_chars)

    if config.max_papers is not None:
        papers = papers.head(config.max_papers)

    # Init LLM clients
    llm_screen = Gemini(model=config.model_screen)
    llm_generate = Gemini(model=config.model_generate)

    # Build process function as closure
    def process_paper(row: dict) -> dict:
        try:
            # Stage 1: Screen with Flash
            screen_prompt = build_screening_prompt(row, config.topic)
            screen_response = llm_screen.call(screen_prompt, include_thinking=False)
            is_suitable, skip_reason = parse_screening_response(
                screen_response["answer"]
            )

            if not is_suitable:
                return {
                    "skipped": True,
                    "skip_reason": skip_reason,
                    "source_title": row["title"],
                    "source_url": row["url"],
                    "source_authors": row["authors"],
                    "source_year": int(row["year"]),
                    "screened_by": "flash",
                }

            # Stage 2: Generate with Pro
            gen_prompt = build_generation_prompt(row, config.topic)
            gen_response = llm_generate.call(gen_prompt, include_thinking=True)
            parsed = parse_generation_response(gen_response["answer"])
            parsed["source_title"] = row["title"]
            parsed["source_url"] = row["url"]
            parsed["source_authors"] = row["authors"]
            parsed["source_year"] = int(row["year"])
            parsed["thinking"] = gen_response.get("thought")
            parsed["screened_by"] = "flash"
            parsed["generated_by"] = "pro"
            return parsed

        except Exception as e:
            return {
                "skipped": True,
                "skip_reason": f"API error: {e}",
                "source_title": row["title"],
                "source_url": row["url"],
                "source_authors": row["authors"],
                "source_year": int(row["year"]),
            }

    # Convert DataFrame rows to dicts for the runner
    paper_rows = [row.to_dict() for _, row in papers.iterrows()]

    # Load existing results for resume
    generate_dir = config.output_dir / "01_generate"
    generate_dir.mkdir(parents=True, exist_ok=True)
    results_path = generate_dir / "all_papers.json"
    existing = load_json(results_path)

    results = run_concurrent(
        items=paper_rows,
        process_fn=process_paper,
        existing_results=existing,
        item_key_fn=lambda row: row["url"],
        result_key_fn=lambda r: r["source_url"],
        save_fn=lambda rs: save_json(rs, results_path),
        max_workers=config.max_workers,
        label="Generate",
    )

    # Export
    _export_questions(results, config)

    return results


def _export_questions(results: list[dict], config: GenerateConfig) -> None:
    """Export generated questions."""
    questions = [r for r in results if not r.get("skipped")]
    skips = [r for r in results if r.get("skipped")]

    logger.info(
        f"Total: {len(results)}, Questions: {len(questions)}, Skipped: {len(skips)}"
    )

    generate_dir = config.output_dir / "01_generate"
    generate_dir.mkdir(parents=True, exist_ok=True)

    # JSONL — clean question export
    jsonl_path = generate_dir / "questions.jsonl"
    records = []
    for i, q in enumerate(questions, start=1):
        records.append({
            "id": f"q{i:04d}",
            "question": q["question"],
            "topic": q["topic"],
            "region": q["region"],
            "datasets_hint": q["datasets_hint"],
            "verification": q["verification"],
            "citation": q["citation"],
            "source_paper": {
                "title": q["source_title"],
                "authors": q["source_authors"],
                "year": q["source_year"],
                "url": q["source_url"],
            },
        })
    save_jsonl(records, jsonl_path)

    # Individual qNNNN.json files (GeoQuestion-compatible)
    questions_dir = config.output_dir / "questions"
    questions_dir.mkdir(parents=True, exist_ok=True)
    for i, q in enumerate(questions, start=1):
        entry = {
            "question": q["question"],
            "remarks": (
                f"Topic: {q['topic']}\n"
                f"Region: {q['region']}\n"
                f"Datasets hint: {q['datasets_hint']}\n"
                f"Verification: {q['verification']}\n"
                f"Citation: {q['citation']}"
            ),
            "source_paper": {
                "title": q["source_title"],
                "authors": q["source_authors"],
                "year": q["source_year"],
                "url": q["source_url"],
            },
        }
        fname = questions_dir / f"q{i:04d}.json"
        with open(fname, "w") as f:
            json.dump(entry, f, indent=4, ensure_ascii=False)

    logger.info(f"Exported {len(questions)} questions to {generate_dir}")
