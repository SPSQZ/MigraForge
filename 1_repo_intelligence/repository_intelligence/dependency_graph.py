from typing import Dict, List
import networkx as nx

from schemas import DependencyGraph, FileAnalysis, GraphEdge, GraphNode


def _module_to_path_map(files: List[FileAnalysis]) -> Dict[str, str]:
    mapping: Dict[str, str] = {}
    for f in files:
        if f.path.endswith(".py"):
            mod = f.path[:-3].replace("/", ".")
            mapping[mod] = f.path
            if mod.endswith(".__init__"):
                mapping[mod[: -len(".__init__")]] = f.path
    return mapping


def build_dependency_graph(files: List[FileAnalysis]) -> tuple[nx.DiGraph, DependencyGraph]:
    G = nx.DiGraph()
    mod_map = _module_to_path_map(files)

    for f in files:
        G.add_node(f.path, label=f.path, node_type="file", language=f.language)

    for f in files:
        for imp in f.imports:
            target_path = mod_map.get(imp)
            if not target_path:
                for mod_name, path in mod_map.items():
                    if mod_name == imp or mod_name.endswith(f".{imp}"):
                        target_path = path
                        break
            if target_path and target_path != f.path:
                G.add_edge(f.path, target_path, relation="imports")
            elif f.language == "Python":
                root_pkg = imp.split(".")[0]
                if root_pkg in f.external_dependencies:
                    ext_id = f"ext:{root_pkg}"
                    if not G.has_node(ext_id):
                        G.add_node(ext_id, label=root_pkg, node_type="external", language=None)
                    G.add_edge(f.path, ext_id, relation="depends_on")

    nodes = [
        GraphNode(
            id=n,
            label=data.get("label", n),
            node_type=data.get("node_type", "file"),
            language=data.get("language"),
        )
        for n, data in G.nodes(data=True)
    ]
    edges = [
        GraphEdge(source=u, target=v, relation=data.get("relation", "imports"))
        for u, v, data in G.edges(data=True)
    ]
    return G, DependencyGraph(nodes=nodes, edges=edges)
