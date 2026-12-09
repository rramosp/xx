"""Shared concurrent execution engine with resume support.

All three pipeline stages use the same ThreadPoolExecutor + incremental-save
pattern. This module provides a single ``run_concurrent`` function that
replaces the duplicated boilerplate.
"""

from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable

from loguru import logger


def run_concurrent(
    items: list,
    process_fn: Callable[[Any], dict | None],
    existing_results: list[dict],
    item_key_fn: Callable[[Any], str],
    result_key_fn: Callable[[dict], str],
    save_fn: Callable[[list[dict]], None],
    max_workers: int,
    label: str = "Processing",
) -> list[dict]:
    """Run *process_fn* over *items* concurrently with resume and incremental save.

    Parameters
    ----------
    items:
        The items to process.
    process_fn:
        A callable that takes one item and returns a result dict, or ``None``
        to skip. Should be a closure with any extra state (LLM clients, etc.)
        already bound.
    existing_results:
        Previously saved results used for resume (will be mutated in-place).
    item_key_fn:
        Extract a deduplication key from an input item.
    result_key_fn:
        Extract a deduplication key from a result dict.
    save_fn:
        Called after each new result to persist the full results list.
    max_workers:
        Number of concurrent threads.
    label:
        Human-readable label for log messages.

    Returns
    -------
    The full results list (existing + newly processed).
    """
    results = existing_results
    processed_keys = {result_key_fn(r) for r in results}

    pending = [item for item in items if item_key_fn(item) not in processed_keys]
    total = len(items)

    logger.info(
        f"{label}: {len(results)} already processed, "
        f"{len(pending)} remaining out of {total}"
    )
    logger.info(f"Concurrency: {max_workers} workers")

    if not pending:
        logger.info(f"{label}: nothing to process")
        return results

    save_lock = threading.Lock()
    start_time = time.monotonic()
    completed_count = 0

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(process_fn, item): item for item in pending
        }

        for future in as_completed(futures):
            item = futures[future]
            try:
                result = future.result()
            except Exception as e:
                logger.error(
                    f"{label}: unhandled exception for "
                    f"{item_key_fn(item)}: {e}"
                )
                completed_count += 1
                continue

            if result is None:
                completed_count += 1
                continue

            with save_lock:
                results.append(result)
                processed_keys.add(result_key_fn(result))
                save_fn(results)
                completed_count += 1

                # Timing stats
                elapsed = time.monotonic() - start_time
                rate = completed_count / elapsed if elapsed > 0 else 0
                remaining = len(pending) - completed_count
                eta = remaining / rate if rate > 0 else 0

                # Log progress
                skipped = result.get("skipped", False)
                n = len(results)
                progress = (
                    f"[{n}/{total}] "
                    f"({elapsed:.0f}s elapsed, ~{eta:.0f}s remaining, "
                    f"{rate:.1f} items/s)"
                )
                if skipped:
                    reason = result.get("skip_reason", "")
                    title = result.get("source_title", "")
                    logger.info(
                        f"{progress} SKIP: {title[:60]}... | {reason[:200]}"
                    )
                else:
                    question = result.get("question", result.get("id", ""))
                    logger.info(f"{progress} OK  : {str(question)[:80]}")

    total_elapsed = time.monotonic() - start_time
    generated = sum(1 for r in results if not r.get("skipped"))
    skipped = sum(1 for r in results if r.get("skipped"))
    logger.info(
        f"{label}: done in {total_elapsed:.1f}s. "
        f"{generated} generated, {skipped} skipped."
    )

    return results


def load_json(path: Path) -> list[dict]:
    """Load a JSON list from *path*, returning ``[]`` if the file does not exist."""
    if path.exists():
        with open(path) as f:
            return json.load(f)
    return []


def save_json(results: list[dict], path: Path) -> None:
    """Save *results* as a JSON list to *path*."""
    with open(path, "w") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)


def load_jsonl(path: Path) -> list[dict]:
    """Load a JSONL file, returning ``[]`` if the file does not exist."""
    if not path.exists():
        return []
    records = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def save_jsonl(records: list[dict], path: Path) -> None:
    """Save *records* as a JSONL file."""
    with open(path, "w") as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
