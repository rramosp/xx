"""Step 3: Complexity classification of questions and sub-questions.

Classifies each question (and optionally each sub-question) across four
dimensions: category, reproducibility, ambiguity, and domain expertise.
"""

from __future__ import annotations

from loguru import logger

from geostars.genai import Gemini

from .config import ClassifyConfig
from .parsers import parse_classification
from .prompts import build_classification_prompt, build_sub_classification_prompt
from .runner import load_json, run_concurrent, save_json


def classify_questions(config: ClassifyConfig) -> list[dict]:
    """Classify refined questions by complexity.

    Returns the list of classification result dicts.
    """
    # Load refined results
    refined_path = (
        config.output_dir
        / "02_refine"
        / f"refined_v{config.question_version}.json"
    )
    refined = load_json(refined_path)
    if not refined:
        logger.warning(f"No refined results found at {refined_path}")
        return []

    logger.info(f"Loaded {len(refined)} refined questions")

    # Init LLM
    llm = Gemini(model=config.model)

    def classify_question(r: dict) -> dict | None:
        try:
            prompt = build_classification_prompt(r)
            response = llm.call(prompt)
            result = parse_classification(response["answer"], record_id=r["id"])
            result["id"] = r["id"]
            return result
        except Exception as e:
            logger.error(f"ERROR on {r['id']}: {e}")
            return None

    # Load existing for resume
    classify_dir = config.output_dir / "03_classify"
    classify_dir.mkdir(parents=True, exist_ok=True)
    complexity_path = (
        classify_dir
        / f"questions_v{config.complexity_version}_v{config.question_version}.json"
    )
    existing = load_json(complexity_path)

    results = run_concurrent(
        items=refined,
        process_fn=classify_question,
        existing_results=existing,
        item_key_fn=lambda r: r["id"],
        result_key_fn=lambda r: r["id"],
        save_fn=lambda rs: save_json(rs, complexity_path),
        max_workers=config.max_workers,
        label="Classify questions",
    )

    return results


def classify_sub_questions(config: ClassifyConfig) -> list[dict]:
    """Classify individual sub-questions by complexity.

    Returns the list of sub-question classification result dicts.
    """
    # Load refined results
    refined_path = (
        config.output_dir
        / "02_refine"
        / f"refined_v{config.question_version}.json"
    )
    refined = load_json(refined_path)
    if not refined:
        logger.warning(f"No refined results found at {refined_path}")
        return []

    # Build flat list of sub-question tasks
    sub_tasks = []
    for r in refined:
        for i, step in enumerate(r["steps"], 1):
            sub_id = f"{r['id']}_s{i}"
            sub_tasks.append({
                "sub_id": sub_id,
                "parent_id": r["id"],
                "parent_question": r["original_question"],
                "step": step,
                "step_idx": i,
            })

    logger.info(
        f"Sub-questions to classify: {len(sub_tasks)} "
        f"from {len(refined)} parent questions"
    )

    # Init LLM
    llm = Gemini(model=config.model)

    def classify_sub(task: dict) -> dict | None:
        try:
            prompt = build_sub_classification_prompt(
                task["parent_question"], task["step"], task["step_idx"]
            )
            response = llm.call(prompt)
            result = parse_classification(
                response["answer"], record_id=task["sub_id"]
            )
            result["id"] = task["sub_id"]
            result["parent_id"] = task["parent_id"]
            result["step_idx"] = task["step_idx"]
            result["sub_question"] = task["step"]["sub_question"]
            result["expected_answer"] = task["step"]["expected_answer"]
            result["units"] = task["step"].get("units")
            return result
        except Exception as e:
            logger.error(f"ERROR on {task['sub_id']}: {e}")
            return None

    # Load existing for resume
    classify_dir = config.output_dir / "03_classify"
    classify_dir.mkdir(parents=True, exist_ok=True)
    sub_complexity_path = (
        classify_dir
        / f"sub_questions_v{config.complexity_version}_v{config.question_version}.json"
    )
    existing = load_json(sub_complexity_path)

    results = run_concurrent(
        items=sub_tasks,
        process_fn=classify_sub,
        existing_results=existing,
        item_key_fn=lambda t: t["sub_id"],
        result_key_fn=lambda r: r["id"],
        save_fn=lambda rs: save_json(rs, sub_complexity_path),
        max_workers=config.max_workers,
        label="Classify sub-questions",
    )

    return results
