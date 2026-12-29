"""Multi-language static analyzer, manifest parser, and framework/platform detector.

Supports lightweight deterministic parsing without external tree-sitter binaries for:
  - C# (.cs), XAML (.xaml), .csproj
  - C / C++ (.c, .cc, .cpp, .cxx, .h, .hpp)
  - Go (.go), go.mod
  - Rust (.rs), Cargo.toml
  - JavaScript / TypeScript (.js, .jsx, .mjs, .cjs, .ts, .tsx), package.json
  - Java / Kotlin (.java, .kt), pom.xml / build.gradle
  - Python framework/platform flag extraction and manifests (requirements.txt, pyproject.toml)
"""

from __future__ import annotations

import json
import re
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from schemas import ClassInfo, FileAnalysis, FunctionInfo, ManifestSummary

# ---------------------------------------------------------------------------
# Regex extractors per language
# ---------------------------------------------------------------------------

_CS_USING_RE = re.compile(r"^\s*(?:global\s+)?using\s+(?:static\s+)?([A-Za-z0-9_.]+)\s*;", re.MULTILINE)
_CS_NS_RE = re.compile(r"^\s*namespace\s+([A-Za-z0-9_.]+)\s*[;{]", re.MULTILINE)
_CS_TYPE_RE = re.compile(
    r"^\s*(?:public|internal|private|protected|static|sealed|abstract|partial|\s)*"
    r"\b(class|struct|interface|record|enum)\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*:\s*([^{;]+))?",
    re.MULTILINE,
)
_CS_METHOD_RE = re.compile(
    r"^\s*(?:public|internal|private|protected)\s+(?:static\s+|async\s+|virtual\s+|override\s+|partial\s+)*"
    r"([A-Za-z0-9_<>,?.\[\]\s]+?)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)",
    re.MULTILINE,
)

_CPP_INC_RE = re.compile(r'^\s*#\s*include\s*([<"])([^>"]+)[>"]', re.MULTILINE)
_CPP_CLASS_RE = re.compile(r"^\s*(?:class|struct)\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?::\s*[^{;]+)?\{", re.MULTILINE)
_CPP_FUNC_RE = re.compile(
    r"^\s*(?:template\s*<[^>]+>\s*)?(?:inline\s+|static\s+|virtual\s+|constexpr\s+)*"
    r"[A-Za-z_][A-Za-z0-9_:<>*&\s]{0,60}?\b([A-Za-z_][A-Za-z0-9_]*)\s*\(([^;{)]*)\)\s*(?:const\s*)?(?:override\s*)?\{",
    re.MULTILINE,
)

_GO_IMPORT_SINGLE_RE = re.compile(r'^\s*import\s+(?:[A-Za-z0-9_.]+\s+)?"([^"]+)"', re.MULTILINE)
_GO_IMPORT_BLOCK_RE = re.compile(r"import\s*\((.*?)\)", re.DOTALL)
_GO_IMPORT_LINE_RE = re.compile(r'"([^"]+)"')
_GO_FUNC_RE = re.compile(r"^\s*func\s+(?:\([^)]+\)\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)", re.MULTILINE)
_GO_TYPE_RE = re.compile(r"^\s*type\s+([A-Za-z_][A-Za-z0-9_]*)\s+(struct|interface)\b", re.MULTILINE)

_RS_USE_RE = re.compile(r"^\s*(?:pub\s+)?use\s+([A-Za-z0-9_:{}*,\s]+);", re.MULTILINE)
_RS_MOD_RE = re.compile(r"^\s*(?:pub\s+)?mod\s+([A-Za-z_][A-Za-z0-9_]*)\s*;", re.MULTILINE)
_RS_FN_RE = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)", re.MULTILINE)
_RS_TYPE_RE = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(struct|enum|trait)\s+([A-Za-z_][A-Za-z0-9_]*)", re.MULTILINE)

_JS_IMPORT_RE = re.compile(
    r"""(?:^\s*import\s+(?:[^'"]+\s+from\s+)?['"]([^'"]+)['"]|require\(\s*['"]([^'"]+)['"]\s*\))""",
    re.MULTILINE,
)
_JS_EXPORT_FUNC_RE = re.compile(
    r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*\(([^)]*)\)",
    re.MULTILINE,
)
_JS_ARROW_RE = re.compile(
    r"^\s*(?:export\s+)?const\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*(?:async\s*)?\(([^)]*)\)\s*(?::[^=]+)?=>",
    re.MULTILINE,
)
_JS_CLASS_RE = re.compile(r"^\s*(?:export\s+)?class\s+([A-Za-z_$][A-Za-z0-9_$]*)(?:\s+extends\s+([A-Za-z0-9_.$]+))?", re.MULTILINE)

_JVM_IMPORT_RE = re.compile(r"^\s*import\s+(?:static\s+)?([A-Za-z0-9_.*]+)\s*;?", re.MULTILINE)
_JVM_CLASS_RE = re.compile(
    r"^\s*(?:public|private|protected|abstract|final|data|sealed|open|\s)*\b(class|interface|enum|record|object)\s+([A-Za-z_][A-Za-z0-9_]*)",
    re.MULTILINE,
)
_JVM_METHOD_RE = re.compile(
    r"^\s*(?:public|private|protected|fun)\s+(?:static\s+|suspend\s+)?[A-Za-z0-9_<>,?.\[\]\s]*?\b([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)",
    re.MULTILINE,
)

_CONTROL_KEYWORDS = {"if", "for", "while", "switch", "catch", "foreach", "return", "new", "using", "lock", "try", "else"}

_CS_STD_PREFIXES = ("System", "Microsoft.Win32", "Windows")
_JVM_STD_PREFIXES = ("java.", "javax.", "kotlin.", "scala.")

_CPP_STD_HEADERS = {
    # C++ standard library
    "algorithm", "any", "array", "atomic", "barrier", "bit", "bitset",
    "cassert", "ccomplex", "cctype", "cerrno", "cfenv", "cfloat", "charconv",
    "chrono", "cinttypes", "ciso646", "climits", "clocale", "cmath", "codecvt",
    "compare", "complex", "concepts", "condition_variable", "coroutine",
    "csetjmp", "csignal", "cstdalign", "cstdarg", "cstdbool", "cstddef",
    "cstdint", "cstdio", "cstdlib", "cstring", "ctgmath", "ctime", "cuchar",
    "cwchar", "cwctype", "deque", "exception", "execution", "expected",
    "filesystem", "format", "forward_list", "fstream", "functional", "future",
    "initializer_list", "iomanip", "ios", "iosfwd", "iostream", "istream",
    "iterator", "latch", "limits", "list", "locale", "map", "mdspan", "memory",
    "memory_resource", "mutex", "new", "numbers", "numeric", "optional",
    "ostream", "print", "queue", "random", "ranges", "ratio", "regex",
    "scoped_allocator", "semaphore", "set", "shared_mutex", "source_location",
    "span", "spanstream", "sstream", "stack", "stacktrace", "stdexcept",
    "stdfloat", "stop_token", "streambuf", "string", "string_view", "strstream",
    "syncstream", "system_error", "thread", "tuple", "type_traits", "typeindex",
    "typeinfo", "unordered_map", "unordered_set", "utility", "valarray",
    "variant", "vector", "version",
    # C standard library
    "assert.h", "complex.h", "ctype.h", "errno.h", "fenv.h", "float.h",
    "inttypes.h", "iso646.h", "limits.h", "locale.h", "math.h", "setjmp.h",
    "signal.h", "stdalign.h", "stdarg.h", "stdatomic.h", "stdbool.h",
    "stddef.h", "stdint.h", "stdio.h", "stdlib.h", "stdnoreturn.h", "string.h",
    "tgmath.h", "threads.h", "time.h", "uchar.h", "wchar.h", "wctype.h",
}

_PLATFORM_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("win32_pinvoke", re.compile(r"\b(?:DllImport|LibraryImport|System\.Runtime\.InteropServices|ctypes\.windll|ctypes\.WinDLL)\b")),
    ("wpf_ui", re.compile(r"(?:System\.Windows(?:\.(?:Media|Interop|Controls|Input))?\b|<Window\b|<UserControl\b|UseWPF\s*>\s*true)")),
    ("winforms_ui", re.compile(r"\b(?:System\.Windows\.Forms|UseWindowsForms\s*>\s*true)\b")),
    ("avalonia_ui", re.compile(r"\bAvalonia\b")),
    ("maui_ui", re.compile(r"\bMicrosoft\.Maui\b")),
    ("flask", re.compile(r"\b(?:from\s+flask\b|import\s+flask\b|Flask\()")),
    ("fastapi", re.compile(r"\b(?:from\s+fastapi\b|import\s+fastapi\b|FastAPI\()")),
    ("django", re.compile(r"\b(?:from\s+django\b|import\s+django\b|DJANGO_SETTINGS_MODULE)\b")),
    ("aspnet", re.compile(r"\bMicrosoft\.AspNetCore\b")),
    ("gin", re.compile(r'"github\.com/gin-gonic/gin"')),
    ("echo", re.compile(r'"github\.com/labstack/echo')),
    ("chi", re.compile(r'"github\.com/go-chi/chi')),
    ("axum", re.compile(r"\baxum::")),
    ("actix_web", re.compile(r"\bactix_web::")),
    ("tokio", re.compile(r"\btokio::")),
    ("express", re.compile(r"""(?:from\s+['"]express['"]|require\(\s*['"]express['"]\s*\))""")),
    ("fastify", re.compile(r"""(?:from\s+['"]fastify['"]|require\(\s*['"]fastify['"]\s*\))""")),
    ("nestjs", re.compile(r"""@nestjs/""")),
    ("react", re.compile(r"""(?:from\s+['"]react['"]|require\(\s*['"]react['"]\s*\))""")),
    ("nextjs", re.compile(r"""(?:from\s+['"]next(?:/[^'"]+)?['"]|require\(\s*['"]next['"]\s*\))""")),
    ("spring_boot", re.compile(r"\borg\.springframework\b")),
    ("async_io", re.compile(r"\b(?:async\s+def|await\s+|async\s+Task|tokio::|async\s+fn|goroutine|\bgo\s+func)\b")),
    ("ctypes_ffi", re.compile(r"\b(?:ctypes|cffi|extern\s+\"C\"|unsafe\s*\{|cgo)\b")),
    ("gpu_compute", re.compile(r"\b(?:torch\.cuda|cudaMalloc|__global__|wgpu|OpenCL)\b")),
    ("sql_db", re.compile(r"\b(?:sqlite3|sqlalchemy|psycopg|pgx|sqlx|prisma|EntityFramework|Hibernate)\b")),
    ("http_client", re.compile(r"\b(?:requests\.|httpx\.|HttpClient|reqwest::|net/http|axios|fetch\()\b")),
    ("imaging", re.compile(r"\b(?:PIL|Image\.open|BitmapSource|WriteableBitmap|System\.Drawing|opencv|cv2)\b")),
    ("serialization", re.compile(r"\b(?:json\.dumps|json\.loads|JsonSerializer|serde_json|encoding/json)\b")),
]

_FRAMEWORK_MAP = {
    "wpf_ui": "WPF",
    "winforms_ui": "WinForms",
    "avalonia_ui": "Avalonia",
    "maui_ui": ".NET MAUI",
    "flask": "Flask",
    "fastapi": "FastAPI",
    "django": "Django",
    "aspnet": "ASP.NET Core",
    "gin": "Gin",
    "echo": "Echo",
    "chi": "Chi",
    "axum": "Axum",
    "actix_web": "Actix Web",
    "tokio": "Tokio",
    "express": "Express",
    "fastify": "Fastify",
    "nestjs": "NestJS",
    "react": "React",
    "nextjs": "Next.js",
    "spring_boot": "Spring Boot",
}

_DATA_LIBS = {"numpy", "pandas", "scipy", "scikit-learn", "sklearn", "torch", "tensorflow", "polars"}
_WEB_API_FRAMEWORKS = {"Flask", "FastAPI", "Django", "ASP.NET Core", "Gin", "Echo", "Chi", "Axum", "Actix Web", "Express", "Fastify", "NestJS", "Spring Boot"}
_DESKTOP_FRAMEWORKS = {"WPF", "WinForms", "Avalonia", ".NET MAUI"}
_WEB_UI_FRAMEWORKS = {"React", "Next.js"}


def _line_of(source: str, offset: int) -> int:
    return source.count("\n", 0, offset) + 1


def detect_platform_flags(source: str, ext: str = "") -> list[str]:
    flags = [name for name, pat in _PLATFORM_PATTERNS if pat.search(source)]
    if ext.lower() == ".xaml" and "wpf_ui" not in flags:
        flags.append("wpf_ui")
    return sorted(set(flags))


def _split_args(raw: str) -> list[str]:
    items = [p.strip() for p in raw.split(",") if p.strip()]
    cleaned: list[str] = []
    for item in items:
        # Keep parameter name cleanly when typed ("int count" -> "count" or "x: number" -> "x").
        tok = item.split("=")[0].strip()
        if ":" in tok:
            cleaned.append(tok.split(":")[0].strip())
        else:
            parts = tok.split()
            cleaned.append(parts[-1] if parts else tok)
    return cleaned[:12]


def parse_multilang_file(meta: dict) -> FileAnalysis:
    """Parse non-Python source files into FileAnalysis with imports, symbols, and platform flags."""
    path: Path = meta["abs_path"]
    lang: str = meta["language"]
    ext = path.suffix.lower()
    source = path.read_text(encoding="utf-8", errors="ignore")

    imports: set[str] = set()
    external_deps: set[str] = set()
    functions: list[FunctionInfo] = []
    classes: list[ClassInfo] = []
    defined_symbols: set[str] = set()
    namespace: str | None = None
    flags = detect_platform_flags(source, ext=ext)

    if lang == "C#":
        ns_match = _CS_NS_RE.search(source)
        if ns_match:
            namespace = ns_match.group(1)
        for m in _CS_USING_RE.finditer(source):
            imp = m.group(1)
            imports.add(imp)
            if not imp.startswith(_CS_STD_PREFIXES):
                external_deps.add(imp.split(".")[0])
        for m in _CS_TYPE_RE.finditer(source):
            kind, name, bases_raw = m.group(1), m.group(2), m.group(3)
            defined_symbols.add(name)
            line = _line_of(source, m.start())
            bases = [b.strip().split("<")[0].strip() for b in bases_raw.split(",")] if bases_raw else []
            classes.append(ClassInfo(name=name, bases=[b for b in bases if b], start_line=line, end_line=line))
        for m in _CS_METHOD_RE.finditer(source):
            ret_type, name, args_raw = m.group(1).strip(), m.group(2), m.group(3)
            if name in _CONTROL_KEYWORDS or name in defined_symbols:
                continue
            line = _line_of(source, m.start())
            functions.append(
                FunctionInfo(name=name, args=_split_args(args_raw), returns=ret_type or None, start_line=line, end_line=line)
            )

    elif lang in {"C", "C++"}:
        for m in _CPP_INC_RE.finditer(source):
            delim, inc = m.group(1), m.group(2)
            imports.add(inc)
            inc_low = inc.strip().lower()
            root_hdr = inc_low.split("/")[0]
            if delim == "<" and inc_low not in _CPP_STD_HEADERS and root_hdr not in _CPP_STD_HEADERS and not inc_low.startswith(("std", "sys/")):
                external_deps.add(inc.split("/")[0])
        for m in _CPP_CLASS_RE.finditer(source):
            name = m.group(1)
            defined_symbols.add(name)
            line = _line_of(source, m.start())
            classes.append(ClassInfo(name=name, start_line=line, end_line=line))
        for m in _CPP_FUNC_RE.finditer(source):
            name, args_raw = m.group(1), m.group(2)
            if name in _CONTROL_KEYWORDS:
                continue
            line = _line_of(source, m.start())
            functions.append(FunctionInfo(name=name, args=_split_args(args_raw), start_line=line, end_line=line))

    elif lang == "Go":
        for m in _GO_IMPORT_SINGLE_RE.finditer(source):
            imp = m.group(1)
            imports.add(imp)
            if "." in imp.split("/")[0]:
                external_deps.add(imp)
        for blk in _GO_IMPORT_BLOCK_RE.finditer(source):
            for lm in _GO_IMPORT_LINE_RE.finditer(blk.group(1)):
                imp = lm.group(1)
                imports.add(imp)
                if "." in imp.split("/")[0]:
                    external_deps.add(imp)
        for m in _GO_TYPE_RE.finditer(source):
            name = m.group(1)
            defined_symbols.add(name)
            line = _line_of(source, m.start())
            classes.append(ClassInfo(name=name, start_line=line, end_line=line))
        for m in _GO_FUNC_RE.finditer(source):
            name, args_raw = m.group(1), m.group(2)
            line = _line_of(source, m.start())
            functions.append(FunctionInfo(name=name, args=_split_args(args_raw), start_line=line, end_line=line))

    elif lang == "Rust":
        for m in _RS_MOD_RE.finditer(source):
            imports.add(f"mod:{m.group(1)}")
        for m in _RS_USE_RE.finditer(source):
            raw = m.group(1).strip()
            root = raw.split("::")[0].strip()
            imports.add(raw)
            if root not in {"std", "core", "alloc", "crate", "self", "super"}:
                external_deps.add(root)
        for m in _RS_TYPE_RE.finditer(source):
            name = m.group(2)
            defined_symbols.add(name)
            line = _line_of(source, m.start())
            classes.append(ClassInfo(name=name, start_line=line, end_line=line))
        for m in _RS_FN_RE.finditer(source):
            name, args_raw = m.group(1), m.group(2)
            line = _line_of(source, m.start())
            functions.append(FunctionInfo(name=name, args=_split_args(args_raw), start_line=line, end_line=line))

    elif lang in {"JavaScript", "TypeScript"}:
        for m in _JS_IMPORT_RE.finditer(source):
            imp = m.group(1) or m.group(2)
            if not imp:
                continue
            imports.add(imp)
            if not imp.startswith((".", "/", "node:")):
                pkg = "/".join(imp.split("/")[:2]) if imp.startswith("@") else imp.split("/")[0]
                external_deps.add(pkg)
        for m in _JS_CLASS_RE.finditer(source):
            name = m.group(1)
            defined_symbols.add(name)
            line = _line_of(source, m.start())
            bases = [m.group(2)] if m.group(2) else []
            classes.append(ClassInfo(name=name, bases=bases, start_line=line, end_line=line))
        for m in _JS_EXPORT_FUNC_RE.finditer(source):
            name, args_raw = m.group(1), m.group(2)
            line = _line_of(source, m.start())
            functions.append(FunctionInfo(name=name, args=_split_args(args_raw), start_line=line, end_line=line))
        for m in _JS_ARROW_RE.finditer(source):
            name, args_raw = m.group(1), m.group(2)
            if any(fn.name == name for fn in functions):
                continue
            line = _line_of(source, m.start())
            functions.append(FunctionInfo(name=name, args=_split_args(args_raw), start_line=line, end_line=line))

    elif lang in {"Java", "Kotlin"}:
        for m in _JVM_IMPORT_RE.finditer(source):
            imp = m.group(1)
            imports.add(imp)
            if not imp.startswith(_JVM_STD_PREFIXES):
                parts = imp.split(".")
                external_deps.add(".".join(parts[:2]) if len(parts) >= 2 else parts[0])
        for m in _JVM_CLASS_RE.finditer(source):
            name = m.group(2)
            defined_symbols.add(name)
            line = _line_of(source, m.start())
            classes.append(ClassInfo(name=name, start_line=line, end_line=line))
        for m in _JVM_METHOD_RE.finditer(source):
            name, args_raw = m.group(1), m.group(2)
            if name in _CONTROL_KEYWORDS:
                continue
            line = _line_of(source, m.start())
            functions.append(FunctionInfo(name=name, args=_split_args(args_raw), start_line=line, end_line=line))

    elif ext == ".xaml":
        # Extract code-behind x:Class reference so XAML ties cleanly to its .xaml.cs sibling.
        xc = re.search(r'x:Class\s*=\s*"([^"]+)"', source)
        if xc:
            cls_name = xc.group(1).split(".")[-1]
            defined_symbols.add(cls_name)
            imports.add(cls_name)

    return FileAnalysis(
        path=meta["path"],
        language=lang,
        size_bytes=meta["size_bytes"],
        line_count=meta["line_count"],
        imports=sorted(imports),
        external_dependencies=sorted(external_deps),
        functions=functions[:60],
        classes=classes[:40],
        platform_flags=flags,
        defined_symbols=sorted(defined_symbols),
        namespace=namespace,
    )


# ---------------------------------------------------------------------------
# Manifest parsers
# ---------------------------------------------------------------------------


def _parse_requirements_txt(path: Path, rel_path: str) -> ManifestSummary:
    deps: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        clean = line.split("#", 1)[0].strip()
        if not clean or clean.startswith("-"):
            continue
        m = re.match(r"^([A-Za-z0-9_.\-]+)(?:\[[^\]]+\])?\s*([=<>!~]=?.+)?$", clean)
        if m:
            deps[m.group(1).lower()] = (m.group(2) or "unpinned").strip()
    return ManifestSummary(path=rel_path, ecosystem="python", kind="requirements.txt", dependencies=deps)


def _parse_pyproject_toml(path: Path, rel_path: str) -> ManifestSummary:
    deps: dict[str, str] = {}
    meta: dict[str, Any] = {}
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8", errors="ignore"))
        proj = data.get("project") or {}
        if proj.get("requires-python"):
            meta["requires_python"] = proj["requires-python"]
        for item in proj.get("dependencies") or []:
            m = re.match(r"^([A-Za-z0-9_.\-]+)(?:\[[^\]]+\])?\s*(.*)$", str(item).strip())
            if m:
                deps[m.group(1).lower()] = m.group(2).strip() or "unpinned"
        poetry_deps = (data.get("tool") or {}).get("poetry", {}).get("dependencies") or {}
        for k, v in poetry_deps.items():
            if k.lower() != "python":
                deps[k.lower()] = str(v) if not isinstance(v, dict) else str(v.get("version", "*"))
    except (ValueError, OSError):
        pass
    return ManifestSummary(path=rel_path, ecosystem="python", kind="pyproject.toml", dependencies=deps, metadata=meta)


def _parse_package_json(path: Path, rel_path: str) -> ManifestSummary:
    deps: dict[str, str] = {}
    dev_deps: dict[str, str] = {}
    meta: dict[str, Any] = {}
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="ignore"))
        if isinstance(data.get("dependencies"), dict):
            deps = {k: str(v) for k, v in data["dependencies"].items()}
        if isinstance(data.get("devDependencies"), dict):
            dev_deps = {k: str(v) for k, v in data["devDependencies"].items()}
        if data.get("name"):
            meta["name"] = str(data["name"])
    except (ValueError, OSError):
        pass
    merged = {**deps, **dev_deps}
    meta["dev_dependency_count"] = len(dev_deps)
    return ManifestSummary(path=rel_path, ecosystem="javascript", kind="package.json", dependencies=merged, metadata=meta)


def _parse_go_mod(path: Path, rel_path: str) -> ManifestSummary:
    deps: dict[str, str] = {}
    meta: dict[str, Any] = {}
    text = path.read_text(encoding="utf-8", errors="ignore")
    mod_m = re.search(r"^\s*module\s+(\S+)", text, re.MULTILINE)
    if mod_m:
        meta["module"] = mod_m.group(1)
    go_m = re.search(r"^\s*go\s+(\S+)", text, re.MULTILINE)
    if go_m:
        meta["go_version"] = go_m.group(1)
    for m in re.finditer(r"^\s*require\s+([^\s(]+)\s+(\S+)", text, re.MULTILINE):
        deps[m.group(1)] = m.group(2)
    for blk in re.finditer(r"require\s*\((.*?)\)", text, re.DOTALL):
        for line in blk.group(1).splitlines():
            clean = line.split("//", 1)[0].strip()
            parts = clean.split()
            if len(parts) >= 2:
                deps[parts[0]] = parts[1]
    return ManifestSummary(path=rel_path, ecosystem="go", kind="go.mod", dependencies=deps, metadata=meta)


def _parse_cargo_toml(path: Path, rel_path: str) -> ManifestSummary:
    deps: dict[str, str] = {}
    meta: dict[str, Any] = {}
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8", errors="ignore"))
        pkg = data.get("package") or {}
        if pkg.get("name"):
            meta["name"] = pkg["name"]
        if pkg.get("edition"):
            meta["edition"] = pkg["edition"]
        for section in ("dependencies", "dev-dependencies"):
            sec = data.get(section) or {}
            if isinstance(sec, dict):
                for k, v in sec.items():
                    if isinstance(v, str):
                        deps[k] = v
                    elif isinstance(v, dict):
                        deps[k] = str(v.get("version", "*"))
    except (ValueError, OSError):
        pass
    return ManifestSummary(path=rel_path, ecosystem="rust", kind="Cargo.toml", dependencies=deps, metadata=meta)


def _parse_csproj(path: Path, rel_path: str) -> ManifestSummary:
    deps: dict[str, str] = {}
    meta: dict[str, Any] = {}
    try:
        raw = path.read_text(encoding="utf-8", errors="ignore")
        root = ET.fromstring(raw)
        for elem in root.iter():
            tag = elem.tag.split("}")[-1]
            if tag == "TargetFramework" and elem.text:
                meta["target_framework"] = elem.text.strip()
            elif tag == "TargetFrameworks" and elem.text:
                meta["target_framework"] = elem.text.strip()
            elif tag == "UseWPF" and elem.text and elem.text.strip().lower() == "true":
                meta["use_wpf"] = True
            elif tag == "UseWindowsForms" and elem.text and elem.text.strip().lower() == "true":
                meta["use_winforms"] = True
            elif tag == "OutputType" and elem.text:
                meta["output_type"] = elem.text.strip()
            elif tag == "PackageReference":
                inc = elem.attrib.get("Include") or elem.attrib.get("Update")
                ver = elem.attrib.get("Version") or "unpinned"
                if inc:
                    deps[inc] = ver
    except (ET.ParseError, OSError):
        pass
    return ManifestSummary(path=rel_path, ecosystem="csharp", kind=".csproj", dependencies=deps, metadata=meta)


def parse_manifests(raw_files: list[dict]) -> list[ManifestSummary]:
    manifests: list[ManifestSummary] = []
    for meta in raw_files:
        path: Path = meta["abs_path"]
        rel = meta["path"]
        name = path.name.lower()
        if name == "requirements.txt":
            manifests.append(_parse_requirements_txt(path, rel))
        elif name == "pyproject.toml":
            manifests.append(_parse_pyproject_toml(path, rel))
        elif name == "package.json":
            manifests.append(_parse_package_json(path, rel))
        elif name == "go.mod":
            manifests.append(_parse_go_mod(path, rel))
        elif name == "cargo.toml":
            manifests.append(_parse_cargo_toml(path, rel))
        elif name.endswith(".csproj"):
            manifests.append(_parse_csproj(path, rel))
    return manifests


# ---------------------------------------------------------------------------
# Repo-level profiling
# ---------------------------------------------------------------------------

_CODE_LANGS = {"Python", "C#", "C++", "C", "Go", "Rust", "TypeScript", "JavaScript", "Java", "Kotlin"}


def infer_repo_profile(
    files: list[FileAnalysis],
    manifests: list[ManifestSummary],
) -> tuple[str, list[str], str, list[str]]:
    """Return (primary_language, frameworks, role, platform_flags)."""
    line_totals: dict[str, int] = {}
    all_flags: set[str] = set()
    all_deps: set[str] = set()

    for f in files:
        if f.language in _CODE_LANGS:
            line_totals[f.language] = line_totals.get(f.language, 0) + max(1, f.line_count)
        all_flags.update(f.platform_flags)
        all_deps.update(d.lower() for d in f.external_dependencies)

    for m in manifests:
        all_deps.update(k.lower() for k in m.dependencies)
        if m.metadata.get("use_wpf"):
            all_flags.add("wpf_ui")
        if m.metadata.get("use_winforms"):
            all_flags.add("winforms_ui")

    # Also infer frameworks from manifests even if source files don't repeat them.
    dep_framework_hints = {
        "flask": "flask",
        "fastapi": "fastapi",
        "django": "django",
        "express": "express",
        "fastify": "fastify",
        "react": "react",
        "next": "nextjs",
        "github.com/gin-gonic/gin": "gin",
        "axum": "axum",
        "actix-web": "actix_web",
        "tokio": "tokio",
        "avalonia": "avalonia_ui",
    }
    for dep_name, flag_name in dep_framework_hints.items():
        if dep_name in all_deps:
            all_flags.add(flag_name)

    primary = max(line_totals, key=lambda k: line_totals[k]) if line_totals else "Unknown"
    frameworks = sorted({_FRAMEWORK_MAP[fl] for fl in all_flags if fl in _FRAMEWORK_MAP})

    if any(fw in _DESKTOP_FRAMEWORKS for fw in frameworks):
        role = "desktop_ui"
    elif any(fw in _WEB_API_FRAMEWORKS for fw in frameworks):
        role = "web_api"
    elif any(fw in _WEB_UI_FRAMEWORKS for fw in frameworks):
        role = "web_frontend"
    elif all_deps & _DATA_LIBS:
        role = "data_compute"
    elif primary in {"C", "C++", "Rust"}:
        role = "systems"
    else:
        role = "library_or_cli"

    return primary, frameworks, role, sorted(all_flags)
