# Repository Intelligence

**Owner:** Member 1  
**Core Areas:** Selective Migration & Migration Blast Radius

This module handles repository ingestion, static code analysis, scope selection, and impact analysis so users can choose exactly what to migrate and see what could break.

## Responsibilities

- Import GitHub repositories or local codebases
- Scan file structure and detect languages / frameworks
- Parse ASTs to extract functions, classes, imports, and signatures
- Build internal and external dependency maps and call graphs
- Support scope selection (function, file, folder, or module)
- Compute migration blast radius (direct & indirect affected components, contracts, tests)
- Estimate migration complexity and risk
- Expose backend APIs for repository and graph analysis

## Inputs & Outputs

- **Input:** GitHub URL or local repository path
- **Output:** Repository structure, selected migration scope, dependency graph, affected components, external dependency usage, and interface contracts
- **Shared Schemas:** `RepositoryAnalysis`, `MigrationScope`, `BlastRadiusReport`

## Suggested Stack

Python, FastAPI, Git, Tree-sitter, Python `ast`, NetworkX, Pydantic

---

Feel free to structure the internals of this folder however works best for you.
