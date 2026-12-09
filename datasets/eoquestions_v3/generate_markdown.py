#!/usr/bin/env python3
"""Generate a formatted Markdown document from Earth Observation question JSON files.

Supports all schema variants in eoquestions_v3, formatting:
- Source journal article metadata and citations
- Questions, ground-truth answers, and paper evidence sub-steps
- Suggested reasoning steps and pipeline explanations
- High-level execution graphs (Mermaid diagrams)
- Google Earth Engine (GEE) Python scripts, execution results, and fix histories
"""

from __future__ import annotations

import argparse
import html
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


def clean_prose(text: str | None, collapse_single_newlines: bool = False) -> str:
    """Clean leading/trailing whitespace, unescape HTML entities, and optionally unwrap hard line breaks."""
    if not text:
        return ""
    # Unescape HTML entities line-by-line while preserving deliberate indentation of nested items
    raw_lines = html.unescape(text).strip("\r\n").splitlines()
    # Dedent uniform leading spaces (e.g., "\n - step 1\n - step 2")
    non_empty = [ln for ln in raw_lines if ln.strip()]
    if non_empty:
        min_indent = min(len(ln) - len(ln.lstrip(" ")) for ln in non_empty)
        if min_indent > 0:
            raw_lines = [ln[min_indent:] if len(ln) >= min_indent else ln for ln in raw_lines]
    cleaned = "\n".join(raw_lines).strip()
    # Fix inline malformed backtick mentions like (````python`) -> (` ```python `)
    cleaned = re.sub(r"\(`{3,}([a-zA-Z0-9_-]+)`\)", r"(` ```\1 `)", cleaned)
    if collapse_single_newlines:
        # Fix accidental mid-word line wraps where uppercase letter was split before lowercase continuation (e.g. "I\nndex")
        cleaned = re.sub(r"\b([A-Z])\n([a-z]{2,})\b", r"\1\2", cleaned)
        # Collapse single newlines within paragraphs while preserving double-newline paragraph breaks
        cleaned = re.sub(r"(?<!\n)\n(?!\n)", " ", cleaned)
        cleaned = re.sub(r" {2,}", " ", cleaned)
    return cleaned


def is_effectively_empty_markdown(text: str | None) -> bool:
    """Return True if text is empty or only contains an empty code fence like ```python\\n\\n```."""
    if not text or not text.strip():
        return True
    stripped = text.strip()
    if re.fullmatch(r"```[a-zA-Z0-9_-]*\s*```", stripped):
        return True
    return False


def format_mermaid_block(graph_text: str | None) -> str:
    """Normalize a raw or fenced Mermaid string into a clean ```mermaid fenced code block."""
    if not graph_text or not graph_text.strip():
        return ""
    raw = graph_text.strip()
    # Strip outer ```mermaid ... ``` or ``` ... ``` fences if already present
    fence_match = re.fullmatch(r"```(?:mermaid)?\s*\n(.*?)\n?```", raw, flags=re.DOTALL)
    if fence_match:
        raw = fence_match.group(1).strip()

    # Quote unquoted rectangular node labels [...] if they contain characters that can trip strict Mermaid parsers
    def _quote_rect_label(match: re.Match[str]) -> str:
        node_id = match.group(1)
        label = match.group(2).strip()
        if label.startswith('"') and label.endswith('"'):
            return match.group(0)
        # Replace <br> with space-separated newline or HTML-free separator if desired, or keep inside quotes
        safe_label = label.replace('"', "'")
        return f'{node_id}["{safe_label}"]'

    normalized_lines: list[str] = []
    for line in raw.splitlines():
        # Match nodeId[label] (not already quoted and not double brackets [[...]])
        updated = re.sub(r"\b([A-Za-z0-9_]+)\[(?!\[)([^\]\n]+)\]", _quote_rect_label, line)
        normalized_lines.append(updated.rstrip())

    body = "\n".join(normalized_lines).strip()
    return f"```mermaid\n{body}\n```"


def format_result_block(result_str: str | None) -> str:
    """Parse <RESULT> XML blocks into a clean Markdown table, falling back to a fenced block."""
    if not result_str or not result_str.strip():
        return ""
    raw = result_str.strip()
    wrapped = f"<ROOT>{raw}</ROOT>"
    try:
        root = ET.fromstring(wrapped)
        results = root.findall("RESULT")
        if results:
            lines = [
                "| Variable | Value | Units |",
                "| :--- | :--- | :--- |",
            ]
            for res in results:
                var_name = (res.findtext("VARIABLE_NAME") or "").strip()
                val = (res.findtext("VALUE") or "").strip()
                units = (res.findtext("UNITS") or "").strip()
                lines.append(f"| `{var_name}` | `{val}` | `{units}` |")
            return "\n".join(lines)
    except ET.ParseError:
        pass
    return f"```xml\n{raw}\n```"


def make_blockquote(text: str) -> str:
    """Render multi-line text safely inside a Markdown blockquote."""
    lines = text.strip().splitlines()
    out: list[str] = []
    for line in lines:
        stripped = line.strip()
        # Prevent accidental nested blockquote if line starts with '>'
        if stripped.startswith(">"):
            stripped = "\\" + stripped
        out.append(f"> {stripped}" if stripped else ">")
    return "\n".join(out)


def natural_sort_key(path: Path) -> tuple[Any, ...]:
    """Sort filenames naturally (e.g., q0029.json before q0030.json before q1111.json)."""
    parts = re.split(r"(\d+)", path.stem)
    return tuple(int(p) if p.isdigit() else p.lower() for p in parts)


def has_any_python_code(data: dict[str, Any]) -> bool:
    """Check whether a question record includes any GEE Python script."""
    if data.get("python_from_graph") or data.get("python_from_graph_fixed"):
        return True
    if (data.get("question_derived") or {}).get("python_code"):
        return True
    if (data.get("reasoning_steps_derived") or {}).get("python_code"):
        return True
    return False


def has_any_graph(data: dict[str, Any]) -> bool:
    """Check whether a question record includes a high-level execution graph."""
    if data.get("abstract_graph"):
        return True
    qd = data.get("question_derived") or {}
    if qd.get("abstract_graph"):
        return True
    if "```mermaid" in (qd.get("python_code_explanation") or ""):
        return True
    return False


def has_any_result(data: dict[str, Any]) -> bool:
    """Check whether a question record includes an executed GEE script output."""
    if data.get("python_from_graph_result") or data.get("python_from_graph_fixed_result"):
        return True
    if (data.get("question_derived") or {}).get("python_code_result"):
        return True
    if (data.get("reasoning_steps_derived") or {}).get("python_code_result"):
        return True
    return False


def render_code_section(
    title: str,
    code: str | None,
    explanation: str | None = None,
    result: str | None = None,
    error: str | None = None,
    thinking: str | None = None,
    remarks: str | None = None,
    include_thinking: bool = True,
) -> list[str]:
    """Render a GEE Python script subsection with optional explanation, result, error, and thinking."""
    if not code or not code.strip():
        return []

    parts: list[str] = [f"#### {title}", ""]

    if explanation and not is_effectively_empty_markdown(explanation):
        parts.append(explanation.strip())
        parts.append("")

    parts.append(f"```python\n{code.strip()}\n```")
    parts.append("")

    if error and error.strip():
        parts.append(f"**Execution Error:** `{error.strip()}`")
        parts.append("")

    if result and result.strip():
        parts.append("**Script Execution Output:**")
        parts.append("")
        parts.append(format_result_block(result))
        parts.append("")

    if remarks and remarks.strip():
        parts.append(f"**Remarks:** {clean_prose(remarks)}")
        parts.append("")

    if include_thinking and thinking and thinking.strip():
        parts.extend(
            [
                "<details>",
                "<summary>Code Generation Thinking Trace</summary>",
                "",
                clean_prose(thinking),
                "",
                "</details>",
                "",
            ]
        )

    return parts


def render_question_entry(
    idx: int,
    file_path: Path,
    data: dict[str, Any],
    include_thinking: bool = True,
    include_fix_history: bool = True,
) -> tuple[str, dict[str, str]]:
    """Render a single JSON file into a Markdown section and return (markdown, summary_row)."""
    file_id = file_path.stem
    ref = data.get("reference_refined_question") or {}
    ref_id = ref.get("id", "N/A")
    paper = ref.get("source_paper") or {}
    paper_title = clean_prose(paper.get("title", "Untitled Source"))
    paper_authors = clean_prose(paper.get("authors", "Unknown"))
    paper_year = str(paper.get("year", "N/A"))
    paper_url = (paper.get("url") or "").strip()

    heading_text = f"{idx}. {file_id} (Ref: {ref_id}) — {paper_title}"
    anchor = re.sub(r"[^a-z0-9_-]", "-", file_id.lower())

    lines: list[str] = [f'<a id="{anchor}"></a>', "", f"## {heading_text}", ""]

    # Source Paper Citation
    citation = f"**Source Article:** *{paper_title}* — {paper_authors} ({paper_year})"
    if paper_url:
        citation += f" | [{paper_url}]({paper_url})"
    lines.append(citation)
    lines.append(f"**Dataset File:** `{file_path.name}` | **Reference ID:** `{ref_id}`")
    lines.append("")

    # Question & Answer
    question_text = clean_prose(data.get("question"), collapse_single_newlines=True)
    final_qa = ref.get("final_qa") or {}
    final_q_text = clean_prose(final_qa.get("question"), collapse_single_newlines=True)
    final_answer = clean_prose(final_qa.get("answer"), collapse_single_newlines=True)
    original_q_text = clean_prose(ref.get("original_question"), collapse_single_newlines=True)

    lines.append("### Question")
    lines.append("")
    lines.append(make_blockquote(question_text or final_q_text or "(No question text provided)"))
    lines.append("")

    # Show refined question if meaningfully distinct from top-level question
    if (
        final_q_text
        and question_text
        and re.sub(r"\W+", "", final_q_text.lower()) != re.sub(r"\W+", "", question_text.lower())
    ):
        lines.extend(
            [
                "<details>",
                "<summary>Full Reference Refined Question</summary>",
                "",
                final_q_text,
                "",
                "</details>",
                "",
            ]
        )

    if final_answer:
        lines.append("### Reference Answer")
        lines.append("")
        lines.append(make_blockquote(final_answer))
        lines.append("")

    # Paper-Derived Decomposition & Evidence Steps
    steps = ref.get("steps") or []
    if steps or original_q_text:
        lines.append("### Article Evidence & Sub-Questions")
        lines.append("")
        if steps:
            for s_idx, step in enumerate(steps, start=1):
                sub_q = clean_prose(step.get("sub_question"), collapse_single_newlines=True)
                exp_ans = clean_prose(str(step.get("expected_answer", "")))
                units = clean_prose(str(step.get("units", "")))
                evidence = clean_prose(step.get("paper_evidence"), collapse_single_newlines=True)
                ans_display = f"`{exp_ans}`" + (f" ({units})" if units else "")
                lines.append(f"{s_idx}. **{sub_q}**")
                lines.append(f"   - **Expected Answer:** {ans_display}")
                if evidence:
                    lines.append(f"   - **Paper Evidence:** {evidence}")
            lines.append("")

        if original_q_text:
            lines.extend(
                [
                    "<details>",
                    "<summary>Original Seed Question</summary>",
                    "",
                    original_q_text,
                    "",
                    "</details>",
                    "",
                ]
            )

    # Suggested Reasoning Steps
    reasoning = data.get("reasoning")
    reasoning_steps = data.get("reasoning_steps")
    qd = data.get("question_derived") or {}
    ag_explanation = qd.get("abstract_graph_explanation")

    if reasoning or reasoning_steps or ag_explanation:
        lines.append("### Suggested Reasoning Steps")
        lines.append("")
        if reasoning and reasoning.strip():
            lines.append(clean_prose(reasoning))
            lines.append("")
        if reasoning_steps and reasoning_steps.strip():
            if reasoning and reasoning.strip():
                lines.append("**Decomposition Prompts:**")
                lines.append("")
            lines.append(clean_prose(reasoning_steps))
            lines.append("")
        if ag_explanation and ag_explanation.strip():
            lines.append("#### Pipeline Explanation")
            lines.append("")
            lines.append(clean_prose(ag_explanation))
            lines.append("")

        remarks = clean_prose(data.get("remarks")) or clean_prose(qd.get("abstract_graph_remarks"))
        if remarks:
            lines.append(f"**Remarks:** {remarks}")
            lines.append("")

        thinking = data.get("thinking") or qd.get("abstract_graph_thinking")
        if include_thinking and thinking and thinking.strip():
            lines.extend(
                [
                    "<details>",
                    "<summary>Reasoning / Graph Thinking Trace</summary>",
                    "",
                    clean_prose(thinking),
                    "",
                    "</details>",
                    "",
                ]
            )

    # High-Level Execution Graph
    raw_graph = data.get("abstract_graph") or qd.get("abstract_graph")
    fix_history = data.get("python_from_graph_fix_history") or []
    latest_fixed_graph = fix_history[-1].get("graph_fixed") if fix_history else None

    if raw_graph and raw_graph.strip():
        lines.append("### High-Level Execution Graph")
        lines.append("")
        lines.append(format_mermaid_block(raw_graph))
        lines.append("")

        if latest_fixed_graph and latest_fixed_graph.strip():
            lines.append("#### Updated Execution Graph (Post-Fix)")
            lines.append("")
            lines.append(format_mermaid_block(latest_fixed_graph))
            lines.append("")

    # Google Earth Engine Python Scripts
    if has_any_python_code(data):
        lines.append("### Google Earth Engine Python Script(s)")
        lines.append("")

        # Case 1: Fixed script from graph exists (e.g. q0037)
        if data.get("python_from_graph_fixed"):
            lines.extend(
                render_code_section(
                    title="GEE Script (Graph-Derived, Fixed)",
                    code=data.get("python_from_graph_fixed"),
                    explanation=data.get("python_from_graph_explanation_fixed"),
                    result=data.get("python_from_graph_fixed_result"),
                    include_thinking=include_thinking,
                )
            )
            if include_fix_history and (data.get("python_from_graph") or fix_history):
                lines.append("<details>")
                lines.append(
                    f"<summary>Initial Script & Iterative Fix History ({len(fix_history)} iteration(s))</summary>"
                )
                lines.append("")
                if data.get("python_from_graph_error"):
                    lines.append(
                        f"**Initial Error:** `{data['python_from_graph_error'].strip()}`"
                    )
                    lines.append("")
                if data.get("python_from_graph"):
                    lines.append("**Initial Graph-Derived Script:**")
                    lines.append("")
                    lines.append(f"```python\n{data['python_from_graph'].strip()}\n```")
                    lines.append("")
                for h_idx, item in enumerate(fix_history, start=1):
                    err = (item.get("code_original_error") or "").strip()
                    expl = clean_prose(item.get("explanation_fixed"))
                    lines.append(f"**Fix Iteration {h_idx}**" + (f" — Error: `{err}`" if err else ""))
                    lines.append("")
                    if expl:
                        lines.append(expl)
                        lines.append("")
                lines.append("</details>")
                lines.append("")

        # Case 2: Standard python_from_graph (without fixed override)
        elif data.get("python_from_graph"):
            lines.extend(
                render_code_section(
                    title="GEE Script (From Execution Graph)",
                    code=data.get("python_from_graph"),
                    result=data.get("python_from_graph_result"),
                    error=data.get("python_from_graph_error"),
                    include_thinking=include_thinking,
                )
            )

        # Case 3: question_derived.python_code
        if qd.get("python_code"):
            # Normalize mermaid blocks inside python_code_explanation if present
            qd_expl = qd.get("python_code_explanation") or ""
            if "```mermaid" in qd_expl:
                qd_expl = re.sub(
                    r"```mermaid\s*\n(.*?)\n?```",
                    lambda m: format_mermaid_block(m.group(0)),
                    qd_expl,
                    flags=re.DOTALL,
                )
            lines.extend(
                render_code_section(
                    title="GEE Script (Question-Derived)",
                    code=qd.get("python_code"),
                    explanation=qd_expl,
                    result=qd.get("python_code_result"),
                    thinking=qd.get("python_code_thinking") or qd.get("ptyhon_code_thinking"),
                    remarks=qd.get("python_code_remarks"),
                    include_thinking=include_thinking,
                )
            )

        # Case 4: reasoning_steps_derived.python_code
        rsd = data.get("reasoning_steps_derived") or {}
        if rsd.get("python_code"):
            lines.extend(
                render_code_section(
                    title="GEE Script (Reasoning-Steps-Derived)",
                    code=rsd.get("python_code"),
                    explanation=rsd.get("python_code_explanation"),
                    result=rsd.get("python_code_result"),
                    thinking=rsd.get("python_code_thinking") or rsd.get("ptyhon_code_thinking"),
                    remarks=rsd.get("python_code_remarks"),
                    include_thinking=include_thinking,
                )
            )

    lines.append("---")
    lines.append("")

    short_title = paper_title if len(paper_title) <= 68 else paper_title[:65].rstrip() + "..."
    summary_info = {
        "idx": str(idx),
        "file_link": f"[`{file_id}`](#{anchor})",
        "ref_id": f"`{ref_id}`",
        "paper": f"{short_title} ({paper_year})",
        "has_graph": "Yes" if has_any_graph(data) else "No",
        "has_code": "Yes" if has_any_python_code(data) else "No",
        "has_result": "Yes" if has_any_result(data) else "No",
    }
    return "\n".join(lines), summary_info


def build_markdown_document(
    json_files: list[Path],
    include_thinking: bool = True,
    include_fix_history: bool = True,
) -> str:
    """Load all JSON files and assemble the complete Markdown document."""
    records: list[tuple[Path, dict[str, Any]]] = []
    for path in json_files:
        with path.open("r", encoding="utf-8") as fp:
            data = json.load(fp)
        records.append((path, data))

    sections: list[str] = []
    summary_rows: list[dict[str, str]] = []

    for idx, (path, data) in enumerate(records, start=1):
        section_md, summary_info = render_question_entry(
            idx=idx,
            file_path=path,
            data=data,
            include_thinking=include_thinking,
            include_fix_history=include_fix_history,
        )
        sections.append(section_md)
        summary_rows.append(summary_info)

    total = len(records)
    n_graphs = sum(1 for _, d in records if has_any_graph(d))
    n_scripts = sum(1 for _, d in records if has_any_python_code(d))
    n_results = sum(1 for _, d in records if has_any_result(d))

    header_lines = [
        "# Earth Observation Questions, Reasoning & GEE Pipelines",
        "",
        (
            f"**Dataset Summary:** **{total}** questions | "
            f"**{n_graphs}** with high-level execution graphs | "
            f"**{n_scripts}** with Google Earth Engine Python scripts | "
            f"**{n_results}** with executed outputs"
        ),
        "",
        "## Table of Contents",
        "",
        "| # | Question File | Ref ID | Source Article | Execution Graph | GEE Python | Executed Output |",
        "| :---: | :--- | :---: | :--- | :---: | :---: | :---: |",
    ]

    for row in summary_rows:
        header_lines.append(
            f"| {row['idx']} | {row['file_link']} | {row['ref_id']} | {row['paper']} | "
            f"{row['has_graph']} | {row['has_code']} | {row['has_result']} |"
        )

    header_lines.extend(["", "---", ""])
    return "\n".join(header_lines) + "\n".join(sections)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate a well-formatted Markdown report from Earth Observation question JSON files."
    )
    parser.add_argument(
        "-i",
        "--input-dir",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="Directory containing the question JSON files (default: script directory).",
    )
    parser.add_argument(
        "-p",
        "--pattern",
        default="*.json",
        help="Glob pattern to match JSON files inside --input-dir (default: '*.json').",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path(__file__).resolve().parent / "eo_questions.md",
        help="Output Markdown file path (default: <input-dir>/eo_questions.md).",
    )
    parser.add_argument(
        "--no-thinking",
        action="store_true",
        help="Omit collapsible model thinking traces from the generated Markdown.",
    )
    parser.add_argument(
        "--no-fix-history",
        action="store_true",
        help="Omit collapsible code-fix iteration history from the generated Markdown.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    input_dir: Path = args.input_dir.resolve()
    if not input_dir.is_dir():
        raise SystemExit(f"Error: Input directory does not exist: {input_dir}")

    json_files = sorted(
        (p for p in input_dir.glob(args.pattern) if p.is_file()),
        key=natural_sort_key,
    )
    if not json_files:
        raise SystemExit(f"No JSON files matching '{args.pattern}' found in {input_dir}")

    markdown_content = build_markdown_document(
        json_files=json_files,
        include_thinking=not args.no_thinking,
        include_fix_history=not args.no_fix_history,
    )

    output_path: Path = args.output.resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(markdown_content, encoding="utf-8")
    print(f"Generated {output_path} from {len(json_files)} JSON file(s) ({len(markdown_content):,} bytes).")


if __name__ == "__main__":
    main()
