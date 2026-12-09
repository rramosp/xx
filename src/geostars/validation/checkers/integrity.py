"""Component 2: Structural DAG integrity checks."""

from __future__ import annotations

from collections import defaultdict

from ..models import (
    ComponentResult,
    MermaidGraph,
    Severity,
    ValidationFinding,
    ValidationStatus,
)


class IntegrityChecker:
    """Validate that a parsed MermaidGraph is a well-formed DAG."""

    def check(self, graph: MermaidGraph) -> ComponentResult:
        findings: list[ValidationFinding] = []

        self._check_non_empty(graph, findings)
        if any(f.severity == Severity.CRITICAL for f in findings):
            return ComponentResult.from_findings("integrity", findings)

        self._check_acyclicity(graph, findings)
        self._check_connectivity(graph, findings)
        self._check_orphans(graph, findings)
        self._check_dataset_roots(graph, findings)
        self._check_has_leaves(graph, findings)
        self._check_type_consistency(graph, findings)

        return ComponentResult.from_findings("integrity", findings)

    # -- individual checks -----------------------------------------

    @staticmethod
    def _check_non_empty(
        graph: MermaidGraph,
        findings: list[ValidationFinding],
    ) -> None:
        if not graph.nodes:
            findings.append(
                ValidationFinding(
                    component="integrity",
                    check_name="non_empty",
                    status=ValidationStatus.FAIL,
                    severity=Severity.CRITICAL,
                    message="Graph has no nodes.",
                )
            )
            return
        if not graph.edges:
            findings.append(
                ValidationFinding(
                    component="integrity",
                    check_name="non_empty",
                    status=ValidationStatus.FAIL,
                    severity=Severity.CRITICAL,
                    message="Graph has no edges.",
                )
            )
            return
        findings.append(
            ValidationFinding(
                component="integrity",
                check_name="non_empty",
                status=ValidationStatus.PASS,
                severity=Severity.INFO,
                message=(
                    f"Graph has {len(graph.nodes)} nodes "
                    f"and {len(graph.edges)} edges."
                ),
            )
        )

    @staticmethod
    def _check_acyclicity(
        graph: MermaidGraph,
        findings: list[ValidationFinding],
    ) -> None:
        adj: dict[str, list[str]] = defaultdict(list)
        for e in graph.edges:
            adj[e.source].append(e.target)

        WHITE, GREY, BLACK = 0, 1, 2
        colour: dict[str, int] = {n.id: WHITE for n in graph.nodes}
        cycle_nodes: list[str] = []

        def dfs(nid: str) -> bool:
            colour[nid] = GREY
            for nb in adj.get(nid, []):
                if colour.get(nb, WHITE) == GREY:
                    cycle_nodes.append(nb)
                    return True
                if colour.get(nb, WHITE) == WHITE and dfs(nb):
                    return True
            colour[nid] = BLACK
            return False

        has_cycle = any(dfs(n.id) for n in graph.nodes if colour[n.id] == WHITE)

        if has_cycle:
            findings.append(
                ValidationFinding(
                    component="integrity",
                    check_name="acyclicity",
                    status=ValidationStatus.FAIL,
                    severity=Severity.CRITICAL,
                    message="Cycle detected in graph.",
                    details={"cycle_nodes": cycle_nodes},
                )
            )
        else:
            findings.append(
                ValidationFinding(
                    component="integrity",
                    check_name="acyclicity",
                    status=ValidationStatus.PASS,
                    severity=Severity.INFO,
                    message="Graph is acyclic.",
                )
            )

    @staticmethod
    def _check_connectivity(
        graph: MermaidGraph,
        findings: list[ValidationFinding],
    ) -> None:
        if not graph.nodes:
            return

        # Build undirected adjacency for weak connectivity
        adj: dict[str, set[str]] = defaultdict(set)
        for e in graph.edges:
            adj[e.source].add(e.target)
            adj[e.target].add(e.source)

        visited: set[str] = set()
        queue = [graph.nodes[0].id]
        while queue:
            nid = queue.pop()
            if nid in visited:
                continue
            visited.add(nid)
            queue.extend(adj.get(nid, set()) - visited)

        all_ids = {n.id for n in graph.nodes}
        unreachable = all_ids - visited

        if unreachable:
            findings.append(
                ValidationFinding(
                    component="integrity",
                    check_name="connectivity",
                    status=ValidationStatus.FAIL,
                    severity=Severity.CRITICAL,
                    message=(
                        f"{len(unreachable)} node(s) not "
                        f"connected to the main component."
                    ),
                    details={"unreachable": sorted(unreachable)},
                )
            )
        else:
            findings.append(
                ValidationFinding(
                    component="integrity",
                    check_name="connectivity",
                    status=ValidationStatus.PASS,
                    severity=Severity.INFO,
                    message="Graph is weakly connected.",
                )
            )

    @staticmethod
    def _check_orphans(
        graph: MermaidGraph,
        findings: list[ValidationFinding],
    ) -> None:
        orphans = graph.orphan_nodes()
        if orphans:
            for o in orphans:
                findings.append(
                    ValidationFinding(
                        component="integrity",
                        check_name="orphan_nodes",
                        status=ValidationStatus.WARN,
                        severity=Severity.WARNING,
                        message=f"Orphan node: {o.id} ({o.label})",
                    )
                )
        else:
            findings.append(
                ValidationFinding(
                    component="integrity",
                    check_name="orphan_nodes",
                    status=ValidationStatus.PASS,
                    severity=Severity.INFO,
                    message="No orphan nodes found.",
                )
            )

    @staticmethod
    def _check_dataset_roots(
        graph: MermaidGraph,
        findings: list[ValidationFinding],
    ) -> None:
        incoming = {e.target for e in graph.edges}
        bad = [n for n in graph.dataset_nodes() if n.id in incoming]
        if bad:
            for n in bad:
                findings.append(
                    ValidationFinding(
                        component="integrity",
                        check_name="dataset_roots",
                        status=ValidationStatus.WARN,
                        severity=Severity.WARNING,
                        message=(
                            f"Dataset node '{n.id}' has "
                            f"incoming edges (should be root)."
                        ),
                    )
                )
        else:
            findings.append(
                ValidationFinding(
                    component="integrity",
                    check_name="dataset_roots",
                    status=ValidationStatus.PASS,
                    severity=Severity.INFO,
                    message="All dataset nodes are roots.",
                )
            )

    @staticmethod
    def _check_has_leaves(
        graph: MermaidGraph,
        findings: list[ValidationFinding],
    ) -> None:
        leaves = graph.leaf_nodes()
        if not leaves:
            findings.append(
                ValidationFinding(
                    component="integrity",
                    check_name="has_leaves",
                    status=ValidationStatus.WARN,
                    severity=Severity.WARNING,
                    message="Graph has no leaf (output) nodes.",
                )
            )
        else:
            findings.append(
                ValidationFinding(
                    component="integrity",
                    check_name="has_leaves",
                    status=ValidationStatus.PASS,
                    severity=Severity.INFO,
                    message=(f"Graph has {len(leaves)} leaf node(s)."),
                )
            )

    _TYPE_HINTS: dict[str, str] = {
        "dataset": "image_collection",
        "filter": "image_collection",
        "reduce": "scalar",
        "mean": "scalar",
        "sum": "scalar",
        "count": "scalar",
        "index": "image",
        "ndvi": "image",
        "clip": "image",
        "export": "result",
    }

    @staticmethod
    def _check_type_consistency(
        graph: MermaidGraph,
        findings: list[ValidationFinding],
    ) -> None:
        node_map = {n.id: n for n in graph.nodes}
        mismatches: list[str] = []

        for edge in graph.edges:
            src = node_map.get(edge.source)
            tgt = node_map.get(edge.target)
            if not src or not tgt:
                continue

            src_label = src.label.lower()
            tgt_label = tgt.label.lower()

            src_type: str | None = None
            for kw, typ in IntegrityChecker._TYPE_HINTS.items():
                if kw in src_label:
                    src_type = typ
                    break

            tgt_type: str | None = None
            for kw, typ in IntegrityChecker._TYPE_HINTS.items():
                if kw in tgt_label:
                    tgt_type = typ
                    break

            if src_type == "scalar" and tgt_type == "image_collection":
                mismatches.append(f"{src.id}({src.label}) -> " f"{tgt.id}({tgt.label})")

        if mismatches:
            for m in mismatches:
                findings.append(
                    ValidationFinding(
                        component="integrity",
                        check_name="type_mismatch",
                        status=ValidationStatus.WARN,
                        severity=Severity.WARNING,
                        message=(
                            f"Type mismatch: scalar output "
                            f"feeds image_collection input: {m}"
                        ),
                    )
                )
        else:
            findings.append(
                ValidationFinding(
                    component="integrity",
                    check_name="type_mismatch",
                    status=ValidationStatus.PASS,
                    severity=Severity.INFO,
                    message="No type mismatches detected.",
                )
            )
