"""Smart same-family target recommendation matrix and transition knowledge base."""

from __future__ import annotations

from typing import Any

# Target recommendations keyed by (normalized primary_language, role/framework hint).
TARGET_MATRIX: dict[str, list[dict[str, Any]]] = {
    "csharp_desktop": [
        {
            "id": "C# Avalonia",
            "label": "C# Avalonia / .NET 8",
            "category": "Same-language cross-platform UI",
            "fit": "best",
            "effort_hint": "medium",
            "perf_gain": "Low–Moderate",
            "maintainability_gain": "High",
            "portability_gain": "High",
            "reason": "Keeps C# business logic intact while replacing Windows-only WPF XAML with cross-platform UI.",
            "warnings": ["Win32 P/Invoke capture calls still require OS-specific backends (macOS/Linux)."],
        },
        {
            "id": "C++",
            "label": "C++ (Native Win32 / Qt)",
            "category": "Native systems & desktop peer",
            "fit": "good",
            "effort_hint": "high",
            "perf_gain": "High",
            "maintainability_gain": "Low",
            "portability_gain": "Moderate",
            "reason": "Strong fit for native screen capture, image stitching, and zero-overhead Win32 interop.",
            "warnings": ["Manual memory management and longer build/debugging cycles."],
        },
        {
            "id": "Rust",
            "label": "Rust (Tauri / windows-rs)",
            "category": "Memory-safe native peer",
            "fit": "good",
            "effort_hint": "high",
            "perf_gain": "High",
            "maintainability_gain": "Moderate",
            "portability_gain": "High",
            "reason": "Memory safety with direct Win32/image-processing crates (`windows`, `image`). Ideal for core stitching logic.",
            "warnings": ["UI layer must be rebuilt (e.g., Tauri/egui/iced); no direct XAML equivalent."],
        },
        {
            "id": "Go",
            "label": "Go (Core logic only)",
            "category": "Mismatch for desktop UI",
            "fit": "poor",
            "effort_hint": "high",
            "perf_gain": "Moderate",
            "maintainability_gain": "Moderate",
            "portability_gain": "Moderate",
            "reason": "Only viable for headless CLI/service logic — not a native WPF/Win32 desktop UI replacement.",
            "warnings": ["No native WPF/XAML equivalent; Win32 interop requires cgo or syscalls."],
        },
    ],
    "csharp_backend": [
        {
            "id": "Go",
            "label": "Go (Gin / Chi)",
            "category": "Backend service peer",
            "fit": "best",
            "effort_hint": "medium",
            "perf_gain": "Moderate",
            "maintainability_gain": "High",
            "portability_gain": "High",
            "reason": "Small static binaries, fast startup, simple concurrency, and lower memory than .NET runtime.",
            "warnings": ["Entity Framework / LINQ patterns require explicit SQL/repository rewrites."],
        },
        {
            "id": "Rust",
            "label": "Rust (Axum / Tokio)",
            "category": "High-performance backend",
            "fit": "good",
            "effort_hint": "high",
            "perf_gain": "High",
            "maintainability_gain": "Moderate",
            "portability_gain": "High",
            "reason": "Predictable tail latency and minimal memory footprint under heavy load.",
            "warnings": ["Steeper async/borrow-checker learning curve vs C# async/await."],
        },
        {
            "id": "Java",
            "label": "Java (Spring Boot)",
            "category": "Managed enterprise peer",
            "fit": "good",
            "effort_hint": "medium",
            "perf_gain": "Low",
            "maintainability_gain": "Moderate",
            "portability_gain": "High",
            "reason": "Closest architectural peer to ASP.NET DI, ORM, and typed enterprise ecosystems.",
            "warnings": ["Similar runtime memory overhead as .NET."],
        },
        {
            "id": "TypeScript",
            "label": "TypeScript (Fastify / NestJS)",
            "category": "Full-stack peer",
            "fit": "moderate",
            "effort_hint": "medium",
            "perf_gain": "Low",
            "maintainability_gain": "Moderate",
            "portability_gain": "High",
            "reason": "Good fit if sharing types/models with a TypeScript web frontend.",
            "warnings": ["Less suited for heavy CPU-bound workloads than Go/Rust."],
        },
    ],
    "python_flask": [
        {
            "id": "FastAPI",
            "label": "Python FastAPI",
            "category": "Same-language framework upgrade",
            "fit": "best",
            "effort_hint": "low",
            "perf_gain": "Moderate",
            "maintainability_gain": "High",
            "portability_gain": "High",
            "reason": "Keeps all Python libraries while adding async ASGI, Pydantic validation, and OpenAPI docs.",
            "warnings": ["Flask extensions, `request`/`g` thread-locals, and blueprints need refactoring."],
        },
        {
            "id": "Django",
            "label": "Python Django / DRF",
            "category": "Batteries-included Python",
            "fit": "moderate",
            "effort_hint": "medium",
            "perf_gain": "Low",
            "maintainability_gain": "Moderate",
            "portability_gain": "High",
            "reason": "Best if you need built-in admin, ORM, auth, and migrations in one framework.",
            "warnings": ["Heavier conventions; overkill for small stateless APIs."],
        },
        {
            "id": "Go",
            "label": "Go (Gin / net/http)",
            "category": "Compiled API service",
            "fit": "good",
            "effort_hint": "medium",
            "perf_gain": "High",
            "maintainability_gain": "Moderate",
            "portability_gain": "High",
            "reason": "Major concurrency and memory improvements with low deployment complexity.",
            "warnings": ["Python ML/data libraries have no drop-in Go equivalents."],
        },
        {
            "id": "Rust",
            "label": "Rust (Axum / Tokio)",
            "category": "Max-efficiency API",
            "fit": "moderate",
            "effort_hint": "high",
            "perf_gain": "High",
            "maintainability_gain": "Moderate",
            "portability_gain": "High",
            "reason": "Lowest latency and RAM for hot paths; consider selectively migrating slow routes first.",
            "warnings": ["Highest rewrite cost compared to upgrading Flask → FastAPI."],
        },
    ],
    "python_general": [
        {
            "id": "Rust",
            "label": "Rust (PyO3 / Native)",
            "category": "Performance & safety upgrade",
            "fit": "best",
            "effort_hint": "medium",
            "perf_gain": "High",
            "maintainability_gain": "Moderate",
            "portability_gain": "High",
            "reason": "Ideal for CPU-bound Python modules (`numpy`/`pandas` hot loops) with PyO3 interop.",
            "warnings": ["Slower compile iteration; dynamic typing must be made explicit."],
        },
        {
            "id": "Go",
            "label": "Go",
            "category": "Concurrent service / CLI",
            "fit": "best",
            "effort_hint": "low",
            "perf_gain": "High",
            "maintainability_gain": "High",
            "portability_gain": "High",
            "reason": "Fastest cross-language path for I/O services, HTTP workers, and standalone CLIs.",
            "warnings": ["Smaller scientific/DataFrame ecosystem than Python."],
        },
        {
            "id": "C++",
            "label": "C++ (pybind11)",
            "category": "Native compute peer",
            "fit": "moderate",
            "effort_hint": "high",
            "perf_gain": "High",
            "maintainability_gain": "Low",
            "portability_gain": "Moderate",
            "reason": "Strong for existing C/CUDA/OpenCV library bindings and ultra-low-level kernels.",
            "warnings": ["Memory-safety risks and complex toolchain/CMake setup."],
        },
        {
            "id": "FastAPI",
            "label": "Python FastAPI",
            "category": "Framework upgrade (if HTTP)",
            "fit": "moderate",
            "effort_hint": "low",
            "perf_gain": "Low–Moderate",
            "maintainability_gain": "High",
            "portability_gain": "High",
            "reason": "Keep Python if code is mostly I/O orchestration or relies heavily on Python libs.",
            "warnings": ["Doesn't speed up pure CPU-bound Python loops on its own."],
        },
    ],
    "go": [
        {
            "id": "Rust",
            "label": "Rust (Axum / Tokio)",
            "category": "Memory-safe systems peer",
            "fit": "best",
            "effort_hint": "high",
            "perf_gain": "Moderate–High",
            "maintainability_gain": "Moderate",
            "portability_gain": "High",
            "reason": "Eliminates GC pauses and adds stronger compile-time safety for latency-sensitive paths.",
            "warnings": ["Goroutines/channels map to async tasks/Tokio; expect slower compile times."],
        },
        {
            "id": "C++",
            "label": "C++",
            "category": "Low-latency native peer",
            "fit": "moderate",
            "effort_hint": "high",
            "perf_gain": "High",
            "maintainability_gain": "Low",
            "portability_gain": "Moderate",
            "reason": "Viable only when raw SIMD/hardware control or C++ SDK integration is mandatory.",
            "warnings": ["Significant loss of Go's simplicity and memory safety."],
        },
        {
            "id": "TypeScript",
            "label": "TypeScript (Fastify / Node)",
            "category": "Web ecosystem peer",
            "fit": "moderate",
            "effort_hint": "medium",
            "perf_gain": "Low",
            "maintainability_gain": "Moderate",
            "portability_gain": "High",
            "reason": "Useful when consolidating backend and frontend onto one TypeScript team stack.",
            "warnings": ["Higher memory usage and weaker multi-core CPU scaling than Go."],
        },
        {
            "id": "Python",
            "label": "Python (FastAPI)",
            "category": "AI / data integration",
            "fit": "moderate",
            "effort_hint": "medium",
            "perf_gain": "Low",
            "maintainability_gain": "Moderate",
            "portability_gain": "High",
            "reason": "Sensible if the service primarily orchestrates ML/data science libraries.",
            "warnings": ["Lower raw throughput and higher RAM under concurrent load."],
        },
    ],
    "cpp": [
        {
            "id": "Rust",
            "label": "Rust",
            "category": "Direct memory-safe systems peer",
            "fit": "best",
            "effort_hint": "high",
            "perf_gain": "Low–Moderate",
            "maintainability_gain": "High",
            "portability_gain": "High",
            "reason": "Comparable native performance while preventing use-after-free, buffer overflows, and data races.",
            "warnings": ["Complex C++ templates, inheritance, and raw pointer graphs require redesign."],
        },
        {
            "id": "Go",
            "label": "Go",
            "category": "Simpler systems / service peer",
            "fit": "good",
            "effort_hint": "medium",
            "perf_gain": "Low",
            "maintainability_gain": "High",
            "portability_gain": "High",
            "reason": "Great choice for network services/tooling where GC pauses are acceptable.",
            "warnings": ["Not suitable for hard real-time, kernel, or zero-GC embedded paths."],
        },
        {
            "id": "C#",
            "label": "C# (.NET 8)",
            "category": "Managed application peer",
            "fit": "good",
            "effort_hint": "medium",
            "perf_gain": "Low",
            "maintainability_gain": "High",
            "portability_gain": "High",
            "reason": "Strong productivity for Windows/cross-platform apps and enterprise APIs.",
            "warnings": ["Introduces managed runtime and GC."],
        },
    ],
    "rust": [
        {
            "id": "Go",
            "label": "Go",
            "category": "Faster-iteration service peer",
            "fit": "best",
            "effort_hint": "medium",
            "perf_gain": "Low",
            "maintainability_gain": "High",
            "portability_gain": "High",
            "reason": "Trades peak speed and borrow-checker rigor for faster onboarding and build times.",
            "warnings": ["Loses compile-time memory/data-race guarantees and zero-GC behavior."],
        },
        {
            "id": "C++",
            "label": "C++",
            "category": "Native ecosystem peer",
            "fit": "good",
            "effort_hint": "high",
            "perf_gain": "Low",
            "maintainability_gain": "Low",
            "portability_gain": "Moderate",
            "reason": "Only when deep C++/CUDA/game-engine SDK compatibility is required.",
            "warnings": ["Gives up Cargo ergonomics and memory safety guarantees."],
        },
        {
            "id": "C#",
            "label": "C# (.NET 8)",
            "category": "Managed app / UI peer",
            "fit": "moderate",
            "effort_hint": "medium",
            "perf_gain": "Low",
            "maintainability_gain": "Moderate",
            "portability_gain": "High",
            "reason": "Practical when team expertise is strongly .NET/desktop focused.",
            "warnings": ["Higher baseline memory footprint."],
        },
    ],
    "javascript": [
        {
            "id": "TypeScript",
            "label": "TypeScript",
            "category": "Incremental same-ecosystem upgrade",
            "fit": "best",
            "effort_hint": "low",
            "perf_gain": "Low",
            "maintainability_gain": "High",
            "portability_gain": "High",
            "reason": "Lowest-risk modernization: file-by-file migration with static typing and zero runtime change.",
            "warnings": ["Requires build step (`tsc`) and type definitions for untyped packages."],
        },
        {
            "id": "Fastify",
            "label": "TypeScript + Fastify",
            "category": "Node framework upgrade",
            "fit": "good",
            "effort_hint": "medium",
            "perf_gain": "Moderate",
            "maintainability_gain": "High",
            "portability_gain": "High",
            "reason": "Drop-in style upgrade from Express with schema validation and better throughput.",
            "warnings": ["Express middleware needs Fastify plugin adaptation."],
        },
        {
            "id": "Go",
            "label": "Go",
            "category": "Compiled backend replacement",
            "fit": "good",
            "effort_hint": "medium",
            "perf_gain": "High",
            "maintainability_gain": "Moderate",
            "portability_gain": "High",
            "reason": "Strong for high-concurrency backend APIs or CLI tools migrating off Node.js.",
            "warnings": ["Only applies to backend/CLI — not browser UI code."],
        },
        {
            "id": "Rust",
            "label": "Rust (Axum / WASM)",
            "category": "Compute / WebAssembly",
            "fit": "moderate",
            "effort_hint": "high",
            "perf_gain": "High",
            "maintainability_gain": "Moderate",
            "portability_gain": "High",
            "reason": "Compile heavy hot loops to WASM or move backend APIs to Axum.",
            "warnings": ["High effort for full-app rewrites; prefer selective modules."],
        },
    ],
    "java": [
        {
            "id": "Kotlin",
            "label": "Kotlin (JVM)",
            "category": "Seamless JVM upgrade",
            "fit": "best",
            "effort_hint": "low",
            "perf_gain": "Low",
            "maintainability_gain": "High",
            "portability_gain": "High",
            "reason": "100% JVM interoperability allows gradual file-by-file migration with null safety.",
            "warnings": ["Still requires JVM runtime."],
        },
        {
            "id": "Go",
            "label": "Go",
            "category": "Cloud-native service peer",
            "fit": "good",
            "effort_hint": "medium",
            "perf_gain": "Moderate",
            "maintainability_gain": "High",
            "portability_gain": "High",
            "reason": "Tiny container images, instant startup, and far lower RAM than JVM microservices.",
            "warnings": ["Spring annotations, AOP, and JPA/Hibernate must be replaced explicitly."],
        },
        {
            "id": "C#",
            "label": "C# (.NET 8)",
            "category": "Managed enterprise peer",
            "fit": "good",
            "effort_hint": "medium",
            "perf_gain": "Low–Moderate",
            "maintainability_gain": "Moderate",
            "portability_gain": "High",
            "reason": "Very close architectural model for teams standardizing on Microsoft/.NET.",
            "warnings": ["Ecosystem rewrite of Spring/Maven dependencies."],
        },
        {
            "id": "Rust",
            "label": "Rust",
            "category": "Ultra-low-latency backend",
            "fit": "moderate",
            "effort_hint": "high",
            "perf_gain": "High",
            "maintainability_gain": "Moderate",
            "portability_gain": "High",
            "reason": "Best when GC pauses and cloud RAM costs dominate spend.",
            "warnings": ["Significant rewrite complexity from Spring/enterprise Java."],
        },
    ],
}

# Common library / framework mappings across popular transitions.
TRANSITION_DEPENDENCY_MAPS: dict[str, dict[str, tuple[str, str, str]]] = {
    # source_dep_lower -> target_key -> (replacement, effort, note)
    "flask": {
        "fastapi": ("fastapi + uvicorn", "medium", "Replace `@app.route` with `@app.get/post`, move request body to Pydantic models, convert `g`/hooks to `Depends()`."),
        "django": ("django + djangorestframework", "medium", "Reorganize routes into `urls.py` + views/serializers."),
        "go": ("github.com/gin-gonic/gin (or net/http)", "medium", "Map decorators to Gin handlers; return explicit JSON structs."),
        "rust": ("axum + tokio + serde_json", "high", "Define async handler functions with `State`/`Json` extractors."),
    },
    "requests": {
        "fastapi": ("httpx (AsyncClient)", "low", "Avoid blocking `requests` inside `async def` routes; use `httpx.AsyncClient`."),
        "go": ("net/http (stdlib)", "low", "Built into Go standard library; check response status manually."),
        "rust": ("reqwest (with blocking or async)", "low", "Use `reqwest` with `serde_json` for typed responses."),
        "c++": ("cpr (or libcurl)", "medium", "Add libcurl/cpr via CMake or vcpkg."),
    },
    "sqlalchemy": {
        "fastapi": ("sqlalchemy 2.0 (async) / sqlmodel", "medium", "Pair with `asyncpg` or `aiosqlite` and FastAPI session dependency."),
        "go": ("sqlc / pgx / gorm", "medium", "Replace dynamic ORM queries with typed SQL or GORM models."),
        "rust": ("sqlx / diesel", "high", "Use compile-time checked queries with `sqlx`."),
    },
    "pydantic": {
        "fastapi": ("pydantic (native)", "low", "First-class integration in FastAPI request/response schemas."),
        "go": ("encoding/json + go-playground/validator", "medium", "Use struct tags for JSON binding and validation."),
        "rust": ("serde + validator", "medium", "Derive `Serialize`/`Deserialize` on strongly typed structs."),
    },
    "numpy": {
        "rust": ("ndarray 0.16.1", "medium", "Explicit shapes/dtypes; guard unequal lengths before `dot`."),
        "go": ("gonum.org/v1/gonum v0.15.0", "low", "2D/1D float64 slices; guard lengths before `floats.Dot`."),
        "c++": ("xtensor / Eigen", "high", "Template-based matrix/tensor math via CMake."),
    },
    "pandas": {
        "rust": ("polars", "medium", "Use immutable LazyFrame/DataFrame expressions instead of in-place mutation."),
        "go": ("gota (archived — check forks)", "high", "Gota is archived upstream; evaluate custom structs or SQL/DuckDB."),
        "c++": ("Apache Arrow / DataFrame", "high", "Higher boilerplate and manual schema typing."),
    },
    "pillow": {
        "rust": ("image 0.25", "low", "Explicit RGB/RGBA conversions via `to_rgb8()`/`to_rgba8()`."),
        "go": ("github.com/disintegration/imaging", "low", "Check format support for newer codecs like WebP/AVIF."),
        "c++": ("OpenCV / stb_image", "medium", "Explicit buffer lifetime and build linkage."),
    },
    "express": {
        "typescript": ("express + @types/express", "low", "Add strict `Request`/`Response` typings incrementally."),
        "fastify": ("fastify + @fastify/cors", "medium", "Convert Express `(req, res, next)` middleware to Fastify plugins/hooks."),
        "go": ("github.com/gin-gonic/gin / chi", "medium", "Map routes and middleware chain to typed Go handlers."),
        "rust": ("axum + tower-http", "high", "Port middleware to Tower layers."),
    },
    "gin": {
        "rust": ("axum + tokio", "medium", "Map Gin context methods to Axum extractors and typed responses."),
        "c++": ("drogon / crow", "high", "Replace goroutine handlers with async event loop."),
        "typescript": ("fastify", "medium", "Replace Go structs with Zod/TypeBox schemas."),
        "python": ("fastapi", "medium", "Replace Gin routers with APIRouter + Pydantic models."),
    },
    "echo": {
        "rust": ("axum + tokio", "medium", "Port Echo middleware to Tower layers."),
        "typescript": ("fastify", "medium", "Convert route groups to Fastify plugins."),
    },
    "axios": {
        "go": ("net/http", "low", "Standard library HTTP client with explicit timeout context."),
        "rust": ("reqwest", "low", "Async HTTP client with `serde` JSON decoding."),
        "typescript": ("axios (typed) or native fetch", "low", "Add generic response interfaces `axios.get<T>()`."),
    },
    "system.windows": {
        "c# avalonia": ("Avalonia.Controls / Avalonia.Media", "high", "Rewrite WPF XAML views/bindings; replace Win32 handles with platform abstractions."),
        "c++": ("Win32 API / Qt 6", "high", "Direct native Win32 or cross-platform Qt widgets."),
        "rust": ("tauri / egui / iced + windows-rs", "high", "Separate UI shell from core logic crate."),
        "go": ("NO DIRECT EQUIVALENT (headless only)", "high", "Go lacks a native WPF/XAML desktop equivalent; keep UI separate."),
    },
    "system.runtime.interopservices": {
        "c# avalonia": ("Platform-specific capture adapters", "high", "Isolate P/Invoke calls behind an interface; add macOS/Linux implementations."),
        "c++": ("Direct Win32/OS headers", "medium", "Native calls become direct — no P/Invoke marshaling needed."),
        "rust": ("windows-rs / extern \"C\"", "medium", "Wrap `unsafe` OS calls in safe Rust module boundaries."),
        "go": ("syscall / cgo (Windows-only)", "high", "Losers portability; prefer isolating behind subprocess or C helper."),
    },
}

# Known platform-coupling blocker definitions.
PLATFORM_BLOCKERS: dict[str, dict[str, str]] = {
    "wpf_ui": {
        "title": "Windows-only WPF / XAML UI Coupling",
        "severity": "high",
        "detail": "Uses `System.Windows` / XAML views that cannot run natively on Linux/macOS or inside non-WPF runtimes.",
        "mitigation": "Extract pure business logic into a headless library first; rebuild UI behind an adapter (Avalonia, Tauri, or Qt).",
    },
    "winforms_ui": {
        "title": "Windows Forms UI Lock-in",
        "severity": "high",
        "detail": "Tightly coupled to GDI+/WinForms message loop.",
        "mitigation": "Decouple logic from event handlers before migrating UI to Avalonia or web shell.",
    },
    "win32_pinvoke": {
        "title": "Native Win32 P/Invoke / Interop Calls",
        "severity": "high",
        "detail": "Direct OS API bindings (`DllImport` / `ctypes.windll`) bypass runtime portability and can crash if signatures mismatch.",
        "mitigation": "Define a small platform interface (`CaptureBackend`) with OS-specific implementations and contract tests.",
    },
    "ctypes_ffi": {
        "title": "Raw FFI / Unsafe Memory Boundary",
        "severity": "medium",
        "detail": "Contains `ctypes`, `cffi`, `cgo`, or `unsafe` interop that must be audited for ownership and ABI safety.",
        "mitigation": "Keep FFI boundary minimal; validate buffer lengths and error codes explicitly on both sides.",
    },
    "gpu_compute": {
        "title": "GPU / CUDA Hardware Dependency",
        "severity": "high",
        "detail": "References GPU/CUDA APIs that require matching native drivers and SDKs in the target language.",
        "mitigation": "Verify target GPU bindings (`cudarc`, `wgpu`, or C++ bridge) before committing.",
    },
    "imaging": {
        "title": "Image Encoding / Pixel-Buffer Handling",
        "severity": "medium",
        "detail": "Color formats (BGRA/RGBA/RGB), DPI scaling, and stride alignment often differ subtly across imaging libraries.",
        "mitigation": "Add golden-image / pixel-tolerance parity tests comparing dimensions, channels, and checksums.",
    },
    "async_io": {
        "title": "Concurrency / Async Execution Model Shift",
        "severity": "medium",
        "detail": "Sync vs async models differ across runtimes (e.g., Flask sync threads vs FastAPI event loop, Go goroutines vs Rust Tokio).",
        "mitigation": "Audit blocking calls, shared mutable state, and cancellation/timeout semantics.",
    },
    "sql_db": {
        "title": "Database / ORM Coupling",
        "severity": "medium",
        "detail": "ORM sessions, migrations, and transaction boundaries rarely map 1:1 between languages/frameworks.",
        "mitigation": "Lock SQL schema & integration tests before porting data-access repositories.",
    },
}


def _profile_bucket(primary_language: str, frameworks: list[str], role: str) -> str:
    lang = primary_language.lower()
    fws = {f.lower() for f in frameworks}
    if lang == "c#":
        if role == "desktop_ui" or "wpf" in fws or "winforms" in fws:
            return "csharp_desktop"
        return "csharp_backend"
    if lang == "python":
        if "flask" in fws:
            return "python_flask"
        return "python_general"
    if lang == "go":
        return "go"
    if lang in {"c++", "c"}:
        return "cpp"
    if lang == "rust":
        return "rust"
    if lang in {"javascript", "typescript"}:
        return "javascript"
    if lang in {"java", "kotlin"}:
        return "java"
    return "python_general"


def recommend_targets(
    primary_language: str,
    frameworks: list[str],
    role: str,
    platform_flags: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Return ranked, family-appropriate target options for the analyzed repo/scope."""
    bucket = _profile_bucket(primary_language, frameworks, role)
    base = [dict(item) for item in TARGET_MATRIX.get(bucket, TARGET_MATRIX["python_general"])]
    flags = set(platform_flags or [])
    if "wpf_ui" in flags or "win32_pinvoke" in flags:
        for opt in base:
            if opt["id"] == "Go" and opt["fit"] != "poor":
                opt["fit"] = "poor"
                opt["warnings"] = list(opt["warnings"]) + [
                    "Detected Windows UI / P/Invoke coupling — poor fit for full Go migration."
                ]
    return base


def determine_verification_mode(
    primary_language: str,
    selected_paths: list[str],
    target: str,
    platform_flags: list[str] | None = None,
) -> tuple[str, str]:
    """Autonomously decide whether optional Docker sandbox verification applies."""
    lang = primary_language.lower()
    tgt = target.lower().strip()
    flags = set(platform_flags or [])
    count = len(selected_paths)

    if count == 0:
        return "intelligence_only", "No files selected; running static intelligence mode."
    if count > 3:
        return (
            "intelligence_only",
            f"{count} files selected (>3 files) — using Migration Intelligence & Plan mode (no Docker sandbox).",
        )
    if flags & {"wpf_ui", "winforms_ui", "win32_pinvoke", "gpu_compute"}:
        return (
            "intelligence_only",
            "Desktop UI / OS-interop / GPU coupling detected — using Migration Intelligence & Plan mode (no Docker sandbox).",
        )
    if lang == "python" and tgt in {"rust", "go"} and "flask" not in flags and "django" not in flags:
        return (
            "sandbox_optional",
            f"Small pure-Python slice ({count} file(s)) targeting {target} — full plan ready + optional Docker verification available.",
        )
    return (
        "intelligence_only",
        f"{primary_language} → {target} uses Migration Intelligence & Plan mode (validation test suite generated without Docker).",
    )
