from typing import List, Set
import networkx as nx

from schemas import BlastRadiusReport, FileAnalysis


def calculate_blast_radius(
    repo_id: str,
    selected_paths: List[str],
    graph: nx.DiGraph,
    files: List[FileAnalysis],
) -> BlastRadiusReport:
    file_map = {f.path: f for f in files}
    selected_set = set(selected_paths)

    direct: Set[str] = set()
    indirect: Set[str] = set()
    affected_deps: Set[str] = set()
    affected_interfaces: Set[str] = set()

    for target in selected_paths:
        if target in file_map:
            f = file_map[target]
            affected_deps.update(f.external_dependencies)
            for fn in f.functions:
                affected_interfaces.add(f"{target}:{fn.name}({', '.join(fn.args)})")
            for cls in f.classes:
                affected_interfaces.add(f"{target}:class {cls.name}")

        if not graph.has_node(target):
            continue

        for pred in graph.predecessors(target):
            if pred not in selected_set and graph.nodes[pred].get("node_type") == "file":
                direct.add(pred)

        for anc in nx.ancestors(graph, target):
            if anc not in selected_set and anc not in direct and graph.nodes[anc].get("node_type") == "file":
                indirect.add(anc)

    total_impacted = len(direct) + len(indirect)
    total_files = max(len(files), 1)
    risk_score = round(min(100.0, (total_impacted / total_files) * 100 + len(affected_deps) * 5), 1)

    if risk_score < 25:
        risk_level = "Low"
    elif risk_score < 60:
        risk_level = "Medium"
    else:
        risk_level = "High"

    summary = (
        f"Migrating {len(selected_paths)} file(s) directly affects {len(direct)} file(s) "
        f"and indirectly affects {len(indirect)} file(s), with {len(affected_deps)} external "
        f"dependency(ies) in scope."
    )

    return BlastRadiusReport(
        repo_id=repo_id,
        selected_paths=selected_paths,
        direct_dependents=sorted(direct),
        indirect_dependents=sorted(indirect),
        affected_dependencies=sorted(affected_deps),
        affected_interfaces=sorted(affected_interfaces),
        risk_level=risk_level,
        risk_score=risk_score,
        summary=summary,
    )
