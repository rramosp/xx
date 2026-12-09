#!/usr/bin/env python3
"""Convert the generated Earth Observation Markdown document (eo_questions.md) to DOCX.

Features:
- Renders all ```mermaid execution graphs into crisp high-DPI diagrams via Graphviz (dot)
  and embeds them directly into the Word document, scaled cleanly to page margins.
- Preserves syntax-highlighted Python/XML code blocks inside bordered, shaded boxes.
- Formats Markdown tables (with repeating headers & alternating row shading), callout
  blockquotes, nested numbered/bulleted lists, inline code, math symbols, and clickable
  external URLs as well as internal Table-of-Contents bookmark links.
"""

from __future__ import annotations

import argparse
import html
import re
import subprocess
import tempfile
import textwrap
from pathlib import Path
from typing import Any

import docx
from docx.document import Document as DocxDocument
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor
from PIL import Image
from pygments import lex
from pygments.lexers import PythonLexer, TextLexer, XmlLexer
from pygments.token import Comment, Keyword, Literal, Name, Number, Operator, Punctuation, String, Token

# Typography & Palette
FONT_BODY = "Calibri"
FONT_MONO = "DejaVu Sans Mono"
COLOR_TEXT = RGBColor(0x1F, 0x23, 0x28)
COLOR_MUTED = RGBColor(0x57, 0x60, 0x6A)
COLOR_H1 = RGBColor(0x0B, 0x3D, 0x91)
COLOR_H2 = RGBColor(0x17, 0x4E, 0xA6)
COLOR_H3 = RGBColor(0x1A, 0x73, 0xE8)
COLOR_H4 = RGBColor(0x33, 0x41, 0x55)
COLOR_LINK = RGBColor(0x09, 0x69, 0xDA)

# GitHub-Light inspired Pygments token colors
PYGMENTS_COLORS: list[tuple[Any, RGBColor, bool]] = [
    (Comment, RGBColor(0x57, 0x60, 0x6A), False),
    (Keyword, RGBColor(0xCF, 0x22, 0x2E), True),
    (Name.Function, RGBColor(0x82, 0x50, 0xDF), False),
    (Name.Class, RGBColor(0x95, 0x38, 0x00), True),
    (Name.Builtin, RGBColor(0x05, 0x50, 0xAE), False),
    (String, RGBColor(0x0A, 0x30, 0x69), False),
    (Number, RGBColor(0x05, 0x50, 0xAE), False),
    (Literal, RGBColor(0x05, 0x50, 0xAE), False),
    (Operator.Word, RGBColor(0xCF, 0x22, 0x2E), True),
    (Operator, RGBColor(0x05, 0x50, 0xAE), False),
    (Punctuation, RGBColor(0x24, 0x29, 0x2F), False),
]


# ---------------------------------------------------------------------------
# Mermaid -> Graphviz DOT -> High-DPI PNG Renderer
# ---------------------------------------------------------------------------

NODE_DEF_RE = re.compile(
    r"^([A-Za-z0-9_]+)\s*(?:"
    r'\["([^"]*)"\]'
    r"|\[([^\]]*)\]"
    r'|\(\("([^"]*)"\)\)'
    r"|\(\(([^)]*)\)\)"
    r'|\("([^"]*)"\)'
    r"|\(([^)]*)\)"
    r'|\{"([^"]*)"\}'
    r"|\{([^}]*)\}"
    r")?$"
)

ARROW_SPLIT_RE = re.compile(r"\s*(?:-->|==>|-\.->)(?:\|([^|]*)\|)?\s*")


def _wrap_node_label(raw_label: str, width: int = 34) -> str:
    """Convert <br> tags and wrap long lines cleanly for Graphviz node boxes."""
    text = html.unescape(raw_label).strip()
    parts = re.split(r"<br\s*/?>", text, flags=re.IGNORECASE)
    wrapped_lines: list[str] = []
    for part in parts:
        part = part.strip()
        if not part:
            continue
        wrapped = textwrap.fill(
            part,
            width=width,
            break_long_words=False,
            break_on_hyphens=False,
        )
        wrapped_lines.extend(wrapped.splitlines())
    return "\n".join(wrapped_lines)


def _parse_node_endpoint(expr: str, nodes: dict[str, tuple[str, str]]) -> str:
    """Extract node ID (and optional label/shape) from a Mermaid endpoint token."""
    expr = expr.strip()
    match = NODE_DEF_RE.match(expr)
    if not match:
        # Fallback: take leading identifier
        id_match = re.match(r"^([A-Za-z0-9_]+)\s*(.*)$", expr)
        if id_match:
            node_id = id_match.group(1)
            rest = id_match.group(2).strip().strip('[]()"{}')
            if rest:
                nodes[node_id] = (rest, "box")
            elif node_id not in nodes:
                nodes[node_id] = (node_id, "box")
            return node_id
        return expr

    node_id = match.group(1)
    rect_q, rect_u, circ_q, circ_u, round_q, round_u, diam_q, diam_u = match.groups()[1:]
    if rect_q is not None or rect_u is not None:
        label = rect_q if rect_q is not None else rect_u
        nodes[node_id] = (label, "box")
    elif circ_q is not None or circ_u is not None:
        label = circ_q if circ_q is not None else circ_u
        nodes[node_id] = (label, "ellipse")
    elif round_q is not None or round_u is not None:
        label = round_q if round_q is not None else round_u
        nodes[node_id] = (label, "rounded")
    elif diam_q is not None or diam_u is not None:
        label = diam_q if diam_q is not None else diam_u
        nodes[node_id] = (label, "diamond")
    elif node_id not in nodes:
        nodes[node_id] = (node_id, "box")
    return node_id


def mermaid_to_dot(mermaid_code: str) -> str:
    """Translate a Mermaid flowchart/graph block into a styled Graphviz DOT graph."""
    rankdir = "TB"
    nodes: dict[str, tuple[str, str]] = {}  # id -> (label, shape_kind)
    edges: list[tuple[str, str, str]] = []  # (src, dst, edge_label)

    for raw_line in mermaid_code.strip().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("%%"):
            continue
        header_match = re.match(r"^(?:graph|flowchart)\s+(TD|TB|LR|RL|BT)\b", line, re.IGNORECASE)
        if header_match:
            direction = header_match.group(1).upper()
            rankdir = "TB" if direction == "TD" else direction
            continue
        if line.lower().startswith(("subgraph ", "end", "style ", "classdef ", "class ")):
            continue

        # Split chained edges like A[...] --> B[...] --> C[...]
        # ARROW_SPLIT_RE returns [endpoint0, label0, endpoint1, label1, ...]
        tokens = ARROW_SPLIT_RE.split(line)
        if len(tokens) >= 3:
            prev_id = _parse_node_endpoint(tokens[0], nodes)
            for idx in range(1, len(tokens), 2):
                edge_lbl = (tokens[idx] or "").strip()
                dst_id = _parse_node_endpoint(tokens[idx + 1], nodes)
                edges.append((prev_id, dst_id, edge_lbl))
                prev_id = dst_id
        else:
            _parse_node_endpoint(line, nodes)

    in_deg = {nid: 0 for nid in nodes}
    out_deg = {nid: 0 for nid in nodes}
    for src, dst, _ in edges:
        in_deg[dst] = in_deg.get(dst, 0) + 1
        out_deg[src] = out_deg.get(src, 0) + 1

    dot_lines = [
        "digraph G {",
        f"  rankdir={rankdir};",
        '  bgcolor="white";',
        "  pad=0.18;",
        "  nodesep=0.32;",
        "  ranksep=0.40;",
        '  node [fontname="DejaVu Sans", fontsize=10, margin="0.16,0.10", penwidth=1.3];',
        '  edge [fontname="DejaVu Sans", fontsize=9, color="#475569", arrowsize=0.75, penwidth=1.2];',
    ]

    for nid, (raw_label, shape_kind) in nodes.items():
        wrapped = _wrap_node_label(raw_label).replace("\\", "\\\\").replace('"', '\\"')
        # Color-code inputs (sources), outputs (sinks), and intermediate steps
        if in_deg.get(nid, 0) == 0 and out_deg.get(nid, 0) > 0:
            fill, border, font_c = "#E8F0FE", "#1A73E8", "#0D2E6E"
        elif out_deg.get(nid, 0) == 0 and in_deg.get(nid, 0) > 0:
            fill, border, font_c = "#E6F4EA", "#1E8E3E", "#0D4F22"
        else:
            fill, border, font_c = "#F8FAFC", "#64748B", "#1E293B"

        if shape_kind == "diamond":
            shape_attr = 'shape=diamond, style="filled"'
        elif shape_kind == "ellipse":
            shape_attr = 'shape=ellipse, style="filled"'
        else:
            shape_attr = 'shape=box, style="rounded,filled"'

        dot_lines.append(
            f'  "{nid}" [{shape_attr}, fillcolor="{fill}", color="{border}", fontcolor="{font_c}", label="{wrapped}"];'
        )

    for src, dst, elabel in edges:
        if elabel:
            safe_elbl = elabel.replace("\\", "\\\\").replace('"', '\\"')
            dot_lines.append(f'  "{src}" -> "{dst}" [label="{safe_elbl}"];')
        else:
            dot_lines.append(f'  "{src}" -> "{dst}";')

    dot_lines.append("}")
    return "\n".join(dot_lines)


def render_mermaid_to_png(mermaid_code: str, out_png: Path, dpi: int = 220) -> tuple[int, int]:
    """Render Mermaid flowchart code to a PNG via Graphviz `dot` and return (width_px, height_px)."""
    dot_source = mermaid_to_dot(mermaid_code)
    subprocess.run(
        ["dot", "-Tpng", f"-Gdpi={dpi}", "-o", str(out_png)],
        input=dot_source.encode("utf-8"),
        check=True,
        capture_output=True,
    )
    with Image.open(out_png) as img:
        return img.size


# ---------------------------------------------------------------------------
# OpenXML Helpers (Hyperlinks, Bookmarks, Borders, Shading)
# ---------------------------------------------------------------------------

_BOOKMARK_COUNTER = 0


def next_bookmark_id() -> int:
    global _BOOKMARK_COUNTER
    _BOOKMARK_COUNTER += 1
    return _BOOKMARK_COUNTER


def add_bookmark(paragraph: Any, bookmark_name: str) -> None:
    """Attach a Word bookmark anchor to a paragraph for internal TOC links."""
    bm_id = str(next_bookmark_id())
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), bm_id)
    start.set(qn("w:name"), bookmark_name)
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), bm_id)
    paragraph._p.insert(0, start)
    paragraph._p.append(end)


def set_cell_shading(cell: Any, hex_color: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
    tc_pr.append(shd)


def set_cell_margins(cell: Any, top: int = 80, bottom: int = 80, left: int = 120, right: int = 120) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def set_table_borders(table: Any, color: str = "D0D7DE", sz: str = "4") -> None:
    tbl_pr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:bottom w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:left w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:right w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:insideH w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:insideV w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f"</w:tblBorders>"
    )
    tbl_pr.append(borders)


def style_blockquote_paragraph(paragraph: Any, fill_hex: str = "F4F8FE", border_hex: str = "1A73E8") -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    p_bdr = parse_xml(
        f'<w:pBdr {nsdecls("w")}>'
        f'<w:left w:val="single" w:sz="18" w:space="10" w:color="{border_hex}"/>'
        f'<w:top w:val="none" w:sz="0" w:space="4" w:color="auto"/>'
        f'<w:bottom w:val="none" w:sz="0" w:space="4" w:color="auto"/>'
        f'<w:right w:val="none" w:sz="0" w:space="8" w:color="auto"/>'
        f"</w:pBdr>"
    )
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    p_pr.append(p_bdr)
    p_pr.append(shd)
    paragraph.paragraph_format.left_indent = Inches(0.22)
    paragraph.paragraph_format.right_indent = Inches(0.15)
    paragraph.paragraph_format.space_before = Pt(4)
    paragraph.paragraph_format.space_after = Pt(6)


def style_details_banner(paragraph: Any) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    p_bdr = parse_xml(
        f'<w:pBdr {nsdecls("w")}>'
        f'<w:left w:val="single" w:sz="12" w:space="8" w:color="94A3B8"/>'
        f"</w:pBdr>"
    )
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="F1F5F9"/>')
    p_pr.append(p_bdr)
    p_pr.append(shd)
    paragraph.paragraph_format.left_indent = Inches(0.15)
    paragraph.paragraph_format.space_before = Pt(5)
    paragraph.paragraph_format.space_after = Pt(3)


def add_hyperlink(
    paragraph: Any,
    text: str,
    url: str,
    is_code: bool = False,
    font_size_pt: float = 10.5,
) -> None:
    """Insert a clickable external URL or internal #bookmark hyperlink run into a paragraph."""
    hyperlink = OxmlElement("w:hyperlink")
    if url.startswith("#"):
        hyperlink.set(qn("w:anchor"), url[1:])
    else:
        r_id = paragraph.part.relate_to(
            url,
            docx.opc.constants.RELATIONSHIP_TYPE.HYPERLINK,
            is_external=True,
        )
        hyperlink.set(qn("r:id"), r_id)

    new_run = OxmlElement("w:r")
    r_pr = OxmlElement("w:rPr")

    r_fonts = OxmlElement("w:rFonts")
    font_name = FONT_MONO if is_code else FONT_BODY
    r_fonts.set(qn("w:ascii"), font_name)
    r_fonts.set(qn("w:hAnsi"), font_name)
    r_pr.append(r_fonts)

    color = OxmlElement("w:color")
    color.set(qn("w:val"), "0969DA")
    r_pr.append(color)

    u = OxmlElement("w:u")
    u.set(qn("w:val"), "single")
    r_pr.append(u)

    sz = OxmlElement("w:sz")
    sz.set(qn("w:val"), str(int((font_size_pt - 1.0 if is_code else font_size_pt) * 2)))
    r_pr.append(sz)

    if is_code:
        shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="EFF1F3"/>')
        r_pr.append(shd)

    new_run.append(r_pr)
    t_elem = OxmlElement("w:t")
    t_elem.text = text
    new_run.append(t_elem)
    hyperlink.append(new_run)
    paragraph._p.append(hyperlink)


# ---------------------------------------------------------------------------
# Inline Markdown Formatting Parser
# ---------------------------------------------------------------------------

INLINE_TOKEN_RE = re.compile(
    r"(\[(?:`[^`]+`|[^\]]+)\]\([^)]+\))"  # [text](url) or [`code`](url)
    r"|(`+\s*[^`]+?\s*`+)"  # inline `code`
    r"|(\*\*[^*]+\*\*)"  # **bold**
    r"|(\*[^*\n]+\*)"  # *italic*
    r"|(\$[^$\n]+\$)"  # $inline math$
)


def _normalize_latex_math(expr: str) -> str:
    """Convert lightweight inline LaTeX snippets to clean Unicode symbols."""
    inner = expr.strip("$").strip()
    replacements = {
        r"\le": "≤",
        r"\leq": "≤",
        r"\ge": "≥",
        r"\geq": "≥",
        r"\times": "×",
        r"\pm": "±",
        r"\approx": "≈",
        r"\neq": "≠",
        r"\cdot": "·",
    }
    for k, v in replacements.items():
        inner = inner.replace(k, v)
    return re.sub(r"\s+", " ", inner)


def add_inline_runs(
    paragraph: Any,
    text: str,
    base_size_pt: float = 10.5,
    base_color: RGBColor = COLOR_TEXT,
    default_bold: bool = False,
) -> None:
    """Parse inline Markdown formatting and append styled runs to `paragraph`."""
    # Unescape backslash-escaped leading '>' used in blockquotes
    if text.startswith(r"\>"):
        text = text[1:]

    pos = 0
    for match in INLINE_TOKEN_RE.finditer(text):
        if match.start() > pos:
            plain = text[pos : match.start()]
            run = paragraph.add_run(plain)
            run.font.name = FONT_BODY
            run.font.size = Pt(base_size_pt)
            run.font.color.rgb = base_color
            if default_bold:
                run.bold = True

        link_tok, code_tok, bold_tok, italic_tok, math_tok = match.groups()
        if link_tok:
            m_link = re.match(r"^\[(.*)\]\(([^)]+)\)$", link_tok)
            if m_link:
                lbl, href = m_link.group(1), m_link.group(2).strip()
                is_code_lbl = lbl.startswith("`") and lbl.endswith("`")
                clean_lbl = lbl.strip("`") if is_code_lbl else lbl
                add_hyperlink(
                    paragraph,
                    clean_lbl,
                    href,
                    is_code=is_code_lbl,
                    font_size_pt=base_size_pt,
                )
        elif code_tok:
            inner = re.sub(r"^`+\s*|\s*`+$", "", code_tok)
            run = paragraph.add_run(inner)
            run.font.name = FONT_MONO
            run.font.size = Pt(max(8.0, base_size_pt - 1.2))
            run.font.color.rgb = RGBColor(0x1F, 0x23, 0x28)
            if default_bold:
                run.bold = True
            r_pr = run._r.get_or_add_rPr()
            r_pr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="EFF1F3"/>'))
        elif bold_tok:
            inner = bold_tok[2:-2]
            # Recursively support inline code or italic inside bold
            add_inline_runs(
                paragraph,
                inner,
                base_size_pt=base_size_pt,
                base_color=base_color,
                default_bold=True,
            )
        elif italic_tok:
            inner = italic_tok[1:-1]
            run = paragraph.add_run(inner)
            run.italic = True
            if default_bold:
                run.bold = True
            run.font.name = FONT_BODY
            run.font.size = Pt(base_size_pt)
            run.font.color.rgb = base_color
        elif math_tok:
            inner = _normalize_latex_math(math_tok)
            run = paragraph.add_run(inner)
            run.italic = True
            if default_bold:
                run.bold = True
            run.font.name = FONT_BODY
            run.font.size = Pt(base_size_pt)
            run.font.color.rgb = base_color

        pos = match.end()

    if pos < len(text):
        run = paragraph.add_run(text[pos:])
        run.font.name = FONT_BODY
        run.font.size = Pt(base_size_pt)
        run.font.color.rgb = base_color
        if default_bold:
            run.bold = True


# ---------------------------------------------------------------------------
# Code Block & Table Builders
# ---------------------------------------------------------------------------

def _token_style(tok_type: Any) -> tuple[RGBColor, bool]:
    for parent_type, color, is_bold in PYGMENTS_COLORS:
        if tok_type in parent_type:
            return color, is_bold
    return RGBColor(0x24, 0x29, 0x2F), False


def add_code_block(doc: DocxDocument, code: str, lang: str = "python") -> None:
    """Render a syntax-highlighted fenced code block inside a shaded 1x1 Word table."""
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    tbl.columns[0].width = Inches(6.5)
    set_table_borders(tbl, color="D0D7DE", sz="6")

    cell = tbl.cell(0, 0)
    cell.width = Inches(6.5)
    set_cell_shading(cell, "F6F8FA")
    set_cell_margins(cell, top=100, bottom=100, left=140, right=140)

    lang_lower = (lang or "").strip().lower()
    if lang_lower in ("python", "py"):
        lexer = PythonLexer(stripnl=False)
    elif lang_lower == "xml":
        lexer = XmlLexer(stripnl=False)
    else:
        lexer = TextLexer(stripnl=False)

    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.12

    clean_code = code.strip("\r\n")
    for tok_type, tok_val in lex(clean_code, lexer):
        if not tok_val:
            continue
        color, is_bold = _token_style(tok_type)
        parts = tok_val.split("\n")
        for idx, segment in enumerate(parts):
            if segment:
                run = p.add_run(segment)
                run.font.name = FONT_MONO
                run.font.size = Pt(8.5)
                run.font.color.rgb = color
                if is_bold:
                    run.bold = True
            if idx < len(parts) - 1:
                p.add_run().add_break()

    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_before = Pt(0)
    spacer.paragraph_format.space_after = Pt(4)


def _parse_md_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [c.strip() for c in stripped.split("|")]


def add_markdown_table(doc: DocxDocument, table_lines: list[str]) -> None:
    """Render a GitHub-Flavored Markdown table as a styled Word table."""
    if len(table_lines) < 2:
        return

    headers = _parse_md_table_row(table_lines[0])
    align_cells = _parse_md_table_row(table_lines[1])
    alignments: list[WD_ALIGN_PARAGRAPH] = []
    for ac in align_cells:
        if ac.startswith(":") and ac.endswith(":"):
            alignments.append(WD_ALIGN_PARAGRAPH.CENTER)
        elif ac.endswith(":"):
            alignments.append(WD_ALIGN_PARAGRAPH.RIGHT)
        else:
            alignments.append(WD_ALIGN_PARAGRAPH.LEFT)

    data_rows = [_parse_md_table_row(ln) for ln in table_lines[2:] if ln.strip()]
    n_cols = len(headers)

    tbl = doc.add_table(rows=1 + len(data_rows), cols=n_cols)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_borders(tbl, color="CBD5E1", sz="4")

    # Mark header row to repeat across pages
    hdr_row = tbl.rows[0]
    tr_pr = hdr_row._tr.get_or_add_trPr()
    tr_pr.append(OxmlElement("w:tblHeader"))
    tr_pr.append(OxmlElement("w:cantSplit"))

    for c_idx, h_text in enumerate(headers):
        cell = hdr_row.cells[c_idx]
        set_cell_shading(cell, "E8F0FE")
        set_cell_margins(cell, top=80, bottom=80, left=100, right=100)
        p = cell.paragraphs[0]
        p.alignment = alignments[c_idx] if c_idx < len(alignments) else WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_before = Pt(1)
        p.paragraph_format.space_after = Pt(1)
        add_inline_runs(p, h_text, base_size_pt=9.5, base_color=COLOR_H2, default_bold=True)

    for r_idx, row_vals in enumerate(data_rows):
        row = tbl.rows[r_idx + 1]
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        bg_hex = "FFFFFF" if r_idx % 2 == 0 else "F8FAFC"
        for c_idx in range(n_cols):
            val = row_vals[c_idx] if c_idx < len(row_vals) else ""
            cell = row.cells[c_idx]
            set_cell_shading(cell, bg_hex)
            set_cell_margins(cell, top=65, bottom=65, left=100, right=100)
            p = cell.paragraphs[0]
            p.alignment = alignments[c_idx] if c_idx < len(alignments) else WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(1)
            add_inline_runs(p, val, base_size_pt=9.2, base_color=COLOR_TEXT)

    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_before = Pt(0)
    spacer.paragraph_format.space_after = Pt(4)


# ---------------------------------------------------------------------------
# Full Markdown -> DOCX Document Converter
# ---------------------------------------------------------------------------

def configure_document_styles(doc: DocxDocument) -> None:
    for section in doc.sections:
        section.top_margin = Inches(0.8)
        section.bottom_margin = Inches(0.8)
        section.left_margin = Inches(0.85)
        section.right_margin = Inches(0.85)

    normal = doc.styles["Normal"]
    normal.font.name = FONT_BODY
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = COLOR_TEXT


def convert_markdown_to_docx(
    md_path: Path,
    docx_path: Path,
    skip_details: bool = False,
) -> dict[str, int]:
    """Parse `md_path` and build a styled `.docx` file with rendered Mermaid diagrams."""
    md_text = md_path.read_text(encoding="utf-8")
    lines = md_text.splitlines()

    doc = docx.Document()
    configure_document_styles(doc)

    stats = {"headings": 0, "diagrams": 0, "code_blocks": 0, "tables": 0}
    pending_bookmark: str | None = None
    in_details_depth = 0
    seen_first_h2 = False

    with tempfile.TemporaryDirectory(prefix="eo_mermaid_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        i = 0
        n = len(lines)

        while i < n:
            line = lines[i]
            stripped = line.strip()

            # Handle <details> / </details> blocks
            if stripped == "<details>":
                if skip_details:
                    depth = 1
                    i += 1
                    while i < n and depth > 0:
                        s = lines[i].strip()
                        if s == "<details>":
                            depth += 1
                        elif s == "</details>":
                            depth -= 1
                        i += 1
                    continue
                in_details_depth += 1
                i += 1
                continue

            if stripped == "</details>":
                in_details_depth = max(0, in_details_depth - 1)
                i += 1
                continue

            # <summary>...</summary>
            m_sum = re.match(r"^<summary>(.*?)</summary>$", stripped)
            if m_sum:
                summary_title = html.unescape(m_sum.group(1)).strip()
                p = doc.add_paragraph()
                style_details_banner(p)
                add_inline_runs(
                    p,
                    f"▸ {summary_title}",
                    base_size_pt=9.5,
                    base_color=COLOR_H4,
                    default_bold=True,
                )
                i += 1
                continue

            # Explicit anchor <a id="q0029"></a>
            m_anchor = re.match(r'^<a\s+id="([^"]+)"\s*></a>$', stripped)
            if m_anchor:
                pending_bookmark = m_anchor.group(1)
                i += 1
                continue

            # Empty line
            if not stripped:
                i += 1
                continue

            # Horizontal rule ---
            if re.match(r"^-{3,}$", stripped):
                i += 1
                continue

            # Fenced code block ```lang ... ```
            if stripped.startswith("```"):
                lang = stripped[3:].strip()
                code_lines: list[str] = []
                i += 1
                while i < n and not lines[i].strip().startswith("```"):
                    code_lines.append(lines[i])
                    i += 1
                i += 1  # consume closing ```
                block_body = "\n".join(code_lines)

                if lang.lower() == "mermaid":
                    stats["diagrams"] += 1
                    png_path = tmp_dir / f"diagram_{stats['diagrams']:03d}.png"
                    w_px, h_px = render_mermaid_to_png(block_body, png_path, dpi=220)
                    # Compute natural size at 220 DPI and clamp cleanly inside page bounds
                    nat_w_in = w_px / 220.0
                    nat_h_in = h_px / 220.0
                    max_w_in = 6.35
                    max_h_in = 7.20
                    scale = min(1.0, max_w_in / max(nat_w_in, 0.01), max_h_in / max(nat_h_in, 0.01))
                    final_w_in = nat_w_in * scale

                    img_p = doc.add_paragraph()
                    img_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    img_p.paragraph_format.space_before = Pt(4)
                    img_p.paragraph_format.space_after = Pt(8)
                    img_p.add_run().add_picture(str(png_path), width=Inches(final_w_in))
                else:
                    stats["code_blocks"] += 1
                    add_code_block(doc, block_body, lang=lang)
                continue

            # Headings (#, ##, ###, ####)
            m_head = re.match(r"^(#{1,4})\s+(.*)$", stripped)
            if m_head:
                level = len(m_head.group(1))
                head_text = m_head.group(2).strip()
                stats["headings"] += 1

                # Start each question section (## N. qXXXX ...) on a fresh page after the first
                if level == 2 and re.match(r"^\d+\.\s+q\d+", head_text):
                    if seen_first_h2:
                        doc.add_page_break()
                    seen_first_h2 = True

                p = doc.add_paragraph()
                p.paragraph_format.keep_with_next = True
                if level == 1:
                    p.paragraph_format.space_before = Pt(0)
                    p.paragraph_format.space_after = Pt(8)
                    add_inline_runs(p, head_text, base_size_pt=18.0, base_color=COLOR_H1, default_bold=True)
                elif level == 2:
                    p.paragraph_format.space_before = Pt(8)
                    p.paragraph_format.space_after = Pt(6)
                    add_inline_runs(p, head_text, base_size_pt=13.5, base_color=COLOR_H2, default_bold=True)
                    # Add bottom accent border under H2
                    p_pr = p._p.get_or_add_pPr()
                    p_pr.append(
                        parse_xml(
                            f'<w:pBdr {nsdecls("w")}>'
                            f'<w:bottom w:val="single" w:sz="8" w:space="4" w:color="CBD5E1"/>'
                            f"</w:pBdr>"
                        )
                    )
                elif level == 3:
                    p.paragraph_format.space_before = Pt(8)
                    p.paragraph_format.space_after = Pt(4)
                    add_inline_runs(p, head_text, base_size_pt=11.5, base_color=COLOR_H3, default_bold=True)
                else:
                    p.paragraph_format.space_before = Pt(6)
                    p.paragraph_format.space_after = Pt(3)
                    add_inline_runs(p, head_text, base_size_pt=10.5, base_color=COLOR_H4, default_bold=True)

                if pending_bookmark:
                    add_bookmark(p, pending_bookmark)
                    pending_bookmark = None

                i += 1
                continue

            # Markdown Table
            if stripped.startswith("|") and i + 1 < n and re.match(r"^\|[\s:|-]+\|$", lines[i + 1].strip()):
                tbl_lines: list[str] = []
                while i < n and lines[i].strip().startswith("|"):
                    tbl_lines.append(lines[i])
                    i += 1
                stats["tables"] += 1
                add_markdown_table(doc, tbl_lines)
                continue

            # Blockquote (> ...)
            if stripped.startswith(">"):
                bq_parts: list[str] = []
                while i < n and lines[i].strip().startswith(">"):
                    raw_bq = re.sub(r"^>\s?", "", lines[i].strip())
                    bq_parts.append(raw_bq)
                    i += 1
                p = doc.add_paragraph()
                style_blockquote_paragraph(p)
                joined_bq = " ".join(part for part in bq_parts if part)
                add_inline_runs(p, joined_bq, base_size_pt=10.5, base_color=COLOR_TEXT)
                continue

            # Ordered or Unordered List Item
            m_list = re.match(r"^(\s*)(\d+\.|[-*])\s+(.*)$", line)
            if m_list:
                indent_spaces = len(m_list.group(1))
                marker = m_list.group(2)
                item_text = m_list.group(3).strip()

                p = doc.add_paragraph()
                extra_indent = 0.15 if in_details_depth > 0 else 0.0
                if indent_spaces >= 2:
                    p.paragraph_format.left_indent = Inches(0.52 + extra_indent)
                    p.paragraph_format.first_line_indent = Inches(-0.18)
                    prefix = "◦  " if marker in ("-", "*") else f"{marker} "
                else:
                    p.paragraph_format.left_indent = Inches(0.28 + extra_indent)
                    p.paragraph_format.first_line_indent = Inches(-0.20)
                    prefix = "•  " if marker in ("-", "*") else f"{marker} "

                p.paragraph_format.space_before = Pt(1.5)
                p.paragraph_format.space_after = Pt(2.5)
                base_sz = 9.5 if in_details_depth > 0 else 10.2
                run_marker = p.add_run(prefix)
                run_marker.font.name = FONT_BODY
                run_marker.font.size = Pt(base_sz)
                run_marker.font.color.rgb = COLOR_H2 if marker.endswith(".") else COLOR_MUTED
                if marker.endswith("."):
                    run_marker.bold = True

                add_inline_runs(p, item_text, base_size_pt=base_sz, base_color=COLOR_TEXT)
                i += 1
                continue

            # Standard Paragraph (collect contiguous plain text lines)
            para_lines: list[str] = []
            while i < n:
                cur = lines[i]
                cur_s = cur.strip()
                if (
                    not cur_s
                    or cur_s.startswith(("#", "```", ">", "|", "<details>", "</details>", "<summary>", "<a "))
                    or re.match(r"^-{3,}$", cur_s)
                    or re.match(r"^(\s*)(\d+\.|[-*])\s+", cur)
                ):
                    break
                # Notice if two lines in metadata start with **...**, keep them on separate lines
                if para_lines and cur_s.startswith("**") and para_lines[-1].startswith("**"):
                    break
                para_lines.append(cur_s)
                i += 1

            if para_lines:
                p = doc.add_paragraph()
                if in_details_depth > 0:
                    p.paragraph_format.left_indent = Inches(0.18)
                    p.paragraph_format.space_before = Pt(2)
                    p.paragraph_format.space_after = Pt(4)
                    add_inline_runs(p, " ".join(para_lines), base_size_pt=9.5, base_color=COLOR_MUTED)
                else:
                    p.paragraph_format.space_before = Pt(2)
                    p.paragraph_format.space_after = Pt(5)
                    add_inline_runs(p, " ".join(para_lines), base_size_pt=10.5, base_color=COLOR_TEXT)
                if pending_bookmark:
                    add_bookmark(p, pending_bookmark)
                    pending_bookmark = None

    docx_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(docx_path))
    return stats


def parse_args() -> argparse.Namespace:
    default_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(
        description="Convert eo_questions.md to a rich DOCX document with rendered execution graphs."
    )
    parser.add_argument(
        "-i",
        "--input",
        type=Path,
        default=default_dir / "eo_questions.md",
        help="Input Markdown file path (default: eo_questions.md).",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=default_dir / "eo_questions.docx",
        help="Output DOCX file path (default: eo_questions.docx).",
    )
    parser.add_argument(
        "--skip-details",
        action="store_true",
        help="Omit collapsible <details> sections (thinking traces / fix histories) from the DOCX.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    md_path = args.input.resolve()
    if not md_path.is_file():
        raise SystemExit(f"Error: Markdown file not found: {md_path}")

    out_path = args.output.resolve()
    stats = convert_markdown_to_docx(md_path, out_path, skip_details=args.skip_details)
    size_kb = out_path.stat().st_size / 1024.0
    print(
        f"Generated {out_path} ({size_kb:,.1f} KB) — "
        f"{stats['headings']} headings, {stats['diagrams']} rendered graphs, "
        f"{stats['code_blocks']} code blocks, {stats['tables']} tables."
    )


if __name__ == "__main__":
    main()
