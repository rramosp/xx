"""Regex-based parser for the Mermaid DAG subset used by eoquestions."""

from __future__ import annotations

import re

from .models import MermaidEdge, MermaidGraph, MermaidNode

# ------------------------------------------------------------------
# Patterns used by the eoquestions Mermaid graphs
# ------------------------------------------------------------------

# Node definitions: ID[label], ID["label"], ID(label), ID("label")
_NODE_SQUARE = re.compile(
    r"""
    (?:^|[\s&])              # start, whitespace, or & joiner
    ([A-Za-z_]\w*)           # node ID
    \[                       # opening bracket
    "?                       # optional opening quote
    ([^\]"]+?)               # label text (non-greedy)
    "?                       # optional closing quote
    \]                       # closing bracket
    """,
    re.VERBOSE,
)

_NODE_ROUND = re.compile(
    r"""
    (?:^|[\s&])
    ([A-Za-z_]\w*)
    \(
    "?
    ([^)"]+?)
    "?
    \)
    """,
    re.VERBOSE,
)

# Lines to skip
_SKIP_LINE = re.compile(
    r"^\s*(?:%%|style\s|classDef\s|class\s" r"|click\s|linkStyle\s)"
)
_GRAPH_DIR = re.compile(r"^\s*(?:graph|flowchart)\s+(TD|LR|BT|RL)")
_SUBGRAPH_START = re.compile(r"^\s*subgraph\s+(\S+)(?:\s+\[(.+)\])?")
_SUBGRAPH_END = re.compile(r"^\s*end\s*$")

# Dataset heuristic
_DATASET_HINT = re.compile(
    r"Dataset[:\s]|COPERNICUS|MODIS|LANDSAT|USGS|ESA/"
    r"|FAO/|JRC/|NASA/|NOAA/|WorldCover",
    re.IGNORECASE,
)

# Result/output heuristic
_RESULT_HINT = re.compile(
    r"Result|Output|Print|Final",
    re.IGNORECASE,
)


def _clean_label(text: str) -> str:
    """Strip HTML tags (<br/> etc.) and extra whitespace."""
    text = re.sub(r"<br\s*/?>", " ", text)
    return " ".join(text.split())


def _classify_node(node_id: str, label: str) -> str:
    """Heuristic classification of a Mermaid node."""
    if _DATASET_HINT.search(label):
        return "dataset"
    if _RESULT_HINT.search(label):
        return "result"
    return "operation"


def _recover_label(
    original: str,
    nid: str,
    pattern: re.Pattern,  # type: ignore[type-arg]
) -> str | None:
    """Re-match *nid* in the original line to get label."""
    for m in pattern.finditer(original):
        if m.group(1) == nid:
            return m.group(2)
    return None


def _strip_node_defs(line: str) -> str:
    """Replace inline node definitions with just their ID.

    ``A[Label] --> B[Label]`` becomes ``A --> B``
    ``R(Label text)``         becomes ``R``
    """
    # Square brackets (handle nested-safe via non-greedy)
    out = re.sub(r'([A-Za-z_]\w*)\["?[^\]"]*"?\]', r"\1", line)
    # Round brackets
    out = re.sub(r'([A-Za-z_]\w*)\("?[^)"]*"?\)', r"\1", out)
    return out


def _extract_edges_from_line(
    line: str,
) -> list[tuple[str, str, str | None]]:
    """Return (source, target, label|None) tuples from *line*.

    Works on a line where node definitions have already been
    replaced by bare IDs (see ``_strip_node_defs``).
    """
    edges: list[tuple[str, str, str | None]] = []

    # Handle ``A & B --> C`` multi-source syntax: expand into
    # separate ``A --> C`` and ``B --> C`` before further parsing.
    expanded_lines = _expand_ampersand(line)

    for eline in expanded_lines:
        _extract_single_line(eline, edges)

    return edges


def _expand_ampersand(
    line: str,
) -> list[str]:
    """Expand ``A & B -->|lbl| C`` into per-source lines."""
    # Match:  <ids joined by &> <arrow portion> <rest>
    m = re.match(
        r"^\s*((?:[A-Za-z_]\w*\s*&\s*)+[A-Za-z_]\w*)" r"\s*([-.]+-*>.*)",
        line,
    )
    if not m:
        return [line]

    ids = [s.strip() for s in m.group(1).split("&")]
    arrow_rest = m.group(2)
    return [f"{nid} {arrow_rest}" for nid in ids]


def _extract_single_line(
    line: str,
    edges: list[tuple[str, str, str | None]],
) -> None:
    # 1. Pipe-label arrows: A -->|lbl| B  /  A -.->|lbl| B
    #    Also handle space before pipe: A --> |lbl| B
    pipe_re = re.compile(
        r"([A-Za-z_]\w*)" r"\s*[-.]+-*>\s*" r"\|([^|]*)\|\s*" r"([A-Za-z_]\w*)"
    )
    for m in pipe_re.finditer(line):
        edges.append((m.group(1), m.group(3), m.group(2).strip()))

    # 2. Quoted-label arrows: A -- "lbl" --> B
    quoted_re = re.compile(
        r'([A-Za-z_]\w*)\s*--\s*"([^"]*)"\s*-->\s*' r"([A-Za-z_]\w*)"
    )
    for m in quoted_re.finditer(line):
        edges.append((m.group(1), m.group(3), m.group(2).strip()))

    if edges:
        return

    # 3. Plain / chained arrows: A --> B --> C
    ids = re.findall(r"([A-Za-z_]\w*)\s*(?=[-.]+-*>)", line)
    targets = re.findall(r"[-.]+-*>+\s*([A-Za-z_]\w*)", line)
    if ids and targets:
        chain = ids[:1] + targets
        for src, tgt in zip(chain, chain[1:]):
            edges.append((src, tgt, None))


def parse_mermaid(raw: str) -> MermaidGraph:
    """Parse a Mermaid graph string into a ``MermaidGraph``.

    Handles the DAG subset produced by GeoQuestion generation:
    ``graph TD`` / ``flowchart TD`` with square-bracket and
    round-bracket node definitions, ``-->`` / ``-.->`` /
    ``-->|label|`` edges, subgraph blocks, and style directives
    (which are silently discarded).
    """
    nodes_by_id: dict[str, MermaidNode] = {}
    edges: list[MermaidEdge] = []

    def _ensure_node(nid: str, label: str | None = None) -> None:
        if nid in nodes_by_id:
            # Update label only if node was auto-created
            # without a real label.
            if label and nodes_by_id[nid].label == nid:
                clean = _clean_label(label)
                nodes_by_id[nid].label = clean
                nodes_by_id[nid].node_type = _classify_node(nid, clean)
            return
        clean = _clean_label(label) if label else nid
        nodes_by_id[nid] = MermaidNode(
            id=nid,
            label=clean,
            node_type=_classify_node(nid, clean),
        )

    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if _SKIP_LINE.match(stripped):
            continue
        if _GRAPH_DIR.match(stripped):
            continue
        if _SUBGRAPH_START.match(stripped):
            continue
        if _SUBGRAPH_END.match(stripped):
            continue

        # 1. Extract inline node definitions.
        #    First remove quoted edge labels so that text like
        #    ``"Water(2020)"`` doesn't create a false node.
        no_quotes = re.sub(r'"[^"]*"', '""', stripped)
        for pattern in (_NODE_SQUARE, _NODE_ROUND):
            for m in pattern.finditer(no_quotes):
                nid = m.group(1)
                # Recover label from original line
                label = _recover_label(stripped, nid, pattern)
                _ensure_node(nid, label)

        # 2. Strip node defs from line, then extract edges
        #    on the simplified string.
        clean_line = _strip_node_defs(stripped)
        for src, tgt, lbl in _extract_edges_from_line(clean_line):
            _ensure_node(src)
            _ensure_node(tgt)
            edges.append(MermaidEdge(source=src, target=tgt, label=lbl))

    # Post-pass: reclassify leaf nodes as "result" if they
    # have a result-like label.
    outgoing = {e.source for e in edges}
    incoming = {e.target for e in edges}
    for node in nodes_by_id.values():
        if (
            node.node_type == "operation"
            and node.id not in outgoing
            and node.id in incoming
        ):
            if _RESULT_HINT.search(node.label):
                node.node_type = "result"

    return MermaidGraph(
        nodes=list(nodes_by_id.values()),
        edges=edges,
        raw=raw,
    )
