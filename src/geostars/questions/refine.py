"""Step 2: Refine questions into numerically verifiable sub-steps.

Sends each question alongside the **full paper text** to the LLM to extract
concrete numerical findings (percentages, areas, thresholds, dates, counts).
"""

from __future__ import annotations

from loguru import logger

from geostars.genai import Gemini

from .config import RefineConfig
from .corpus import attach_full_text, load_corpus
from .parsers import parse_refinement_steps
from .prompts import build_refinement_prompt
from .runner import load_json, load_jsonl, save_json, save_jsonl


def refine_questions(config: RefineConfig) -> list[dict]:
    """Run the question refinement pipeline.

    1. Load generated questions from JSONL
    2. Load full corpus and join full paper text
    3. Refine each question with the Pro model
    4. Save and export results

    Returns the full refined results list.
    """
    from .runner import run_concurrent

    # Load questions
    questions_path = config.output_dir / "01_generate" / "questions.jsonl"
    questions = load_jsonl(questions_path)
    logger.info(f"Loaded {len(questions)} questions from {questions_path}")

    # Load corpus and attach full text
    logger.info(f"Loading corpus from {config.corpus_dir}")
    corpus = load_corpus(config.corpus_dir)
    questions = attach_full_text(questions, corpus)
    with_text = sum(1 for q in questions if q.get("full_text") is not None)
    logger.info(f"Attached full text to {with_text}/{len(questions)} questions")

    # Init LLM
    logger.info(f"Initializing LLM model: {config.model}")
    llm = Gemini(model=config.model)

    def refine_question(q: dict) -> dict | None:
        if q.get("full_text") is None:
            return None

        try:
            prompt = build_refinement_prompt(q)
            response = llm.call(prompt, include_thinking=True)
            steps, final_qa = parse_refinement_steps(response["answer"])

            return {
                "id": q["id"],
                "original_question": q["question"],
                "source_paper": q["source_paper"],
                "steps": steps,
                "final_qa": final_qa,
                "thinking": response.get("thought"),
                "raw_answer": response["answer"],
            }

        except Exception as e:
            logger.error(f"ERROR on {q['id']}: {e}")
            return None

    # Load existing results for resume
    refine_dir = config.output_dir / "02_refine"
    refine_dir.mkdir(parents=True, exist_ok=True)
    results_path = refine_dir / f"refined_v{config.question_version}.json"
    existing = load_json(results_path)
    logger.info(
        f"Loaded {len(existing)} existing results from {results_path}"
        if existing
        else f"No existing results found; starting fresh"
    )

    refined = run_concurrent(
        items=questions,
        process_fn=refine_question,
        existing_results=existing,
        item_key_fn=lambda q: q["source_paper"]["url"],
        result_key_fn=lambda r: r["source_paper"]["url"],
        save_fn=lambda rs: save_json(rs, results_path),
        max_workers=config.max_workers,
        label="Refine",
    )

    logger.info(f"Refinement complete: {len(refined)} questions refined")

    # Export
    _export_refined(refined, config)

    return refined


def _export_refined(refined: list[dict], config: RefineConfig) -> None:
    """Export refined questions as clean JSONL (without thinking traces)."""
    refine_dir = config.output_dir / "02_refine"
    v = config.question_version

    jsonl_path = refine_dir / f"refined_v{v}.jsonl"
    records = []
    for r in refined:
        records.append({
            "id": r["id"],
            "original_question": r["original_question"],
            "source_paper": r["source_paper"],
            "steps": r["steps"],
            "final_qa": r["final_qa"],
        })
    save_jsonl(records, jsonl_path)

    logger.info(f"Exported {len(refined)} refined questions to {refine_dir}")
