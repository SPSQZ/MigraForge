from typing import List, Dict, Optional, Literal
from pydantic import BaseModel, Field


class FunctionInfo(BaseModel):
    name: str
    args: List[str] = Field(default_factory=list)
    returns: Optional[str] = None
    start_line: int
    end_line: int
    calls: List[str] = Field(default_factory=list)


class ClassInfo(BaseModel):
    name: str
    bases: List[str] = Field(default_factory=list)
    methods: List[FunctionInfo] = Field(default_factory=list)
    start_line: int
    end_line: int


class FileAnalysis(BaseModel):
    path: str
    language: str
    size_bytes: int
    line_count: int
    imports: List[str] = Field(default_factory=list)
    external_dependencies: List[str] = Field(default_factory=list)
    functions: List[FunctionInfo] = Field(default_factory=list)
    classes: List[ClassInfo] = Field(default_factory=list)


class GraphNode(BaseModel):
    id: str
    label: str
    node_type: Literal["file", "external"] = "file"
    language: Optional[str] = None


class GraphEdge(BaseModel):
    source: str
    target: str
    relation: str = "imports"


class DependencyGraph(BaseModel):
    nodes: List[GraphNode] = Field(default_factory=list)
    edges: List[GraphEdge] = Field(default_factory=list)


class RepositoryAnalysis(BaseModel):
    repo_id: str
    source: str
    total_files: int
    languages: Dict[str, int] = Field(default_factory=dict)
    files: List[FileAnalysis] = Field(default_factory=list)
    external_dependencies: List[str] = Field(default_factory=list)
    dependency_graph: DependencyGraph


class MigrationScope(BaseModel):
    repo_id: str
    selected_paths: List[str]
    target_language: Literal["rust", "go", "cpp", "typescript"] = "rust"


class BlastRadiusReport(BaseModel):
    repo_id: str
    selected_paths: List[str]
    direct_dependents: List[str] = Field(default_factory=list)
    indirect_dependents: List[str] = Field(default_factory=list)
    affected_dependencies: List[str] = Field(default_factory=list)
    affected_interfaces: List[str] = Field(default_factory=list)
    risk_level: Literal["Low", "Medium", "High"]
    risk_score: float
    summary: str
