from __future__ import annotations

SYSTEM_PROMPT = (
    "You are an expert software migration engineer. You translate Python source "
    "components into idiomatic, compilable Rust or Go while preserving observable "
    "input/output behavior. You never modify unrelated files, never invent secrets, "
    "and return only the requested structured output."
)


def migration_prompt(context: str, target: str, dependency_mapping_block: str = "") -> str:
    return (
        f"Migrate the selected Python component to {target.upper()}.\n\n"
        "Requirements:\n"
        "1. Preserve exact input/output behavior for every interface contract and test case.\n"
        "2. Return every file needed to build the component (source + Cargo.toml for Rust or go.mod for Go).\n"
        "3. Include a callable entrypoint suitable for JSON stdin/stdout interop.\n"
        "4. Map external dependencies using the provided dependency mapping.\n"
        "5. Use safe, idiomatic code; avoid unsafe blocks where possible.\n"
        f"{dependency_mapping_block}\n"
        "=== CONTEXT ===\n"
        f"{context}\n"
        "=== END CONTEXT ==="
    )


def repair_prompt(error_log: str, context: str, files: list[dict[str, str]], target: str) -> str:
    files_block = "\n".join(
        f"--- FILE {f['path']} ---\n{f['content']}\n--- END FILE ---"
        for f in files
    )
    return (
        f"The {target.upper()} migration failed compilation or functional validation.\n"
        "Fix the errors and return the complete corrected set of files.\n\n"
        "=== ERROR / TEST LOG ===\n"
        f"{error_log[:12000]}\n"
        "=== CURRENT FILES ===\n"
        f"{files_block[:16000]}\n"
        "=== ORIGINAL CONTEXT ===\n"
        f"{context[:12000]}\n"
        "=== END ==="
    )


def test_generation_prompt(context: str, target: str, count: int = 8) -> str:
    return (
        f"Generate {count} diverse input/output test cases for the migrated {target.upper()} "
        "component that verify equivalence with the original Python implementation.\n"
        "Include edge cases, typical values and boundary values. Return JSON-serializable inputs "
        "and expected outputs matching the interface contracts.\n\n"
        f"=== CONTEXT ===\n{context}\n=== END CONTEXT ==="
    )


def interop_prompt(context: str, strategy: str, target: str) -> str:
    return (
        f"Generate interoperability bridge code to call the migrated {target.upper()} component "
        f"from the original Python application using strategy '{strategy}'.\n"
        "The bridge must expose a callable Python function with the same name and signature "
        "as the original interface contract.\n\n"
        f"=== CONTEXT ===\n{context}\n=== END CONTEXT ==="
    )
