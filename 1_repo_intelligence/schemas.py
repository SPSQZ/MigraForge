from typing import List, Dict, Optional, Literal
from pydantic import AliasChoices, BaseModel, Field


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
    platform_flags: List[str] = Field(default_factory=list)
    defined_symbols: List[str] = Field(default_factory=list)
    namespace: Optional[str] = None


class ManifestSummary(BaseModel):
    path: str
    ecosystem: str
    kind: str
    dependencies: Dict[str, str] = Field(default_factory=dict)
    metadata: Dict[str, object] = Field(default_factory=dict)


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
    primary_language: str = "Unknown"
    frameworks: List[str] = Field(default_factory=list)
    role: str = "library_or_cli"
    manifests: List[ManifestSummary] = Field(default_factory=list)
    platform_flags: List[str] = Field(default_factory=list)


class MigrationScope(BaseModel):
    repo_id: str
    selected_paths: List[str]
    target_language: str = "rust"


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


class RepositoryCreateRequest(BaseModel):
    source: str = Field(..., validation_alias=AliasChoices("source", "url"))


class RepositoryCreateResponse(BaseModel):
    repo_id: str
    revision: str
    source: str
    total_files: int
    languages: Dict[str, int] = Field(default_factory=dict)
    external_dependencies: List[str] = Field(default_factory=list)
    analysis: RepositoryAnalysis


class ScopeCreateRequest(BaseModel):
    repo_id: Optional[str] = None
    source: Optional[str] = Field(default=None, validation_alias=AliasChoices("source", "url"))
    scope_id: Optional[str] = None
    path: Optional[str] = None
    paths: List[str] = Field(default_factory=list)
    symbol: Optional[str] = None
    target_languages: List[str] = Field(default_factory=lambda: ["rust", "go"])


class ScopeFile(BaseModel):
    path: str
    content: str


class ScopeResponse(BaseModel):
    scope_id: str
    repo_id: str
    revision: str
    path: str
    selected_paths: List[str] = Field(default_factory=list)
    symbol: Optional[str] = None
    signature: Optional[str] = None
    line_start: Optional[int] = None
    line_end: Optional[int] = None
    source_code: str
    imports: List[str] = Field(default_factory=list)
    extracted_dependencies: List[str] = Field(default_factory=list)
    affected_callers: List[str] = Field(default_factory=list)
    affected_tests: List[str] = Field(default_factory=list)
    files: List[ScopeFile] = Field(default_factory=list)
    primary_language: str = "Unknown"
    frameworks: List[str] = Field(default_factory=list)
    role: str = "library_or_cli"
    platform_flags: List[str] = Field(default_factory=list)
    blast_radius_risk: Literal["low", "medium", "high"] = "low"
    blast_radius: Optional[BlastRadiusReport] = None
