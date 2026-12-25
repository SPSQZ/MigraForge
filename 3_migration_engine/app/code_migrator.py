from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from .context_builder import MigrationContext
from .llm.client import LLMClient, LLMConfigError
from .llm.prompts import migration_prompt
from .shared.schemas import FileRole, GeneratedFile


class GeneratedCodeBundle(BaseModel):
    files: list[GeneratedFile] = Field(default_factory=list)


class MigrationError(RuntimeError):
    pass


class CodeMigrator:
    """Produces target-language files via configured LLM or deterministic fallback."""

    def __init__(self, llm_client: LLMClient | None = None) -> None:
        self.llm_client = llm_client

    def generate(
        self,
        context: MigrationContext,
        llm_client: LLMClient | None = None,
        deterministic: bool = False,
    ) -> list[GeneratedFile]:
        client = llm_client or self.llm_client
        if deterministic or client is None or (client.mock and client.mock_responder is None):
            return deterministic_migration(context)
        prompt = migration_prompt(context.rendered, context.target)
        try:
            bundle = client.generate_structured(prompt, GeneratedCodeBundle)
        except LLMConfigError:
            return deterministic_migration(context)
        if not bundle.files:
            raise MigrationError("LLM returned no files")
        for f in bundle.files:
            if Path(f.path).is_absolute() or ".." in Path(f.path).parts:
                raise MigrationError(f"unsafe generated path: {f.path}")
            if f.role == FileRole.MIGRATED:
                f.language = context.target
        return bundle.files


def _infer_float(node: ast.AST) -> bool:
    for sub in ast.walk(node):
        if isinstance(sub, ast.Constant) and isinstance(sub.value, float):
            return True
        if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.Div):
            return True
    return False


class _Translator:
    def __init__(self, language: str, use_float: bool) -> None:
        self.language = language
        self.use_float = use_float
        self.num_type = "f64" if (language == "rust" and use_float) else ("float64" if (language == "go" and use_float) else ("i64" if language == "rust" else "int"))

    def type_name(self) -> str:
        return self.num_type

    def num(self, value: float | int) -> str:
        if self.use_float:
            return f"{float(value)}"
        return str(int(value))

    def expr(self, node: ast.AST) -> str:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool):
                return "true" if node.value else "false"
            if isinstance(node.value, (int, float)):
                return self.num(node.value)
            if isinstance(node.value, str):
                return json.dumps(node.value)
            raise ValueError(f"unsupported constant: {node.value!r}")
        if isinstance(node, ast.UnaryOp):
            op = "-" if isinstance(node.op, ast.USub) else ("!" if isinstance(node.op, ast.Not) else "+")
            return f"{op}({self.expr(node.operand)})"
        if isinstance(node, ast.BinOp):
            left, right = self.expr(node.left), self.expr(node.right)
            if isinstance(node.op, ast.Add):
                return f"({left} + {right})"
            if isinstance(node.op, ast.Sub):
                return f"({left} - {right})"
            if isinstance(node.op, ast.Mult):
                return f"({left} * {right})"
            if isinstance(node.op, (ast.Div, ast.FloorDiv)):
                return f"({left} / {right})"
            if isinstance(node.op, ast.Mod):
                return f"({left} % {right})"
            if isinstance(node.op, ast.Pow):
                return f"(({left} as i64).pow({right} as u32))" if self.language == "rust" else f"int(math.Pow({left}, {right}))"
            raise ValueError("unsupported binary operator")
        if isinstance(node, ast.BoolOp):
            joiner = " && " if isinstance(node.op, ast.And) else " || "
            return "(" + joiner.join(self.expr(v) for v in node.values) + ")"
        if isinstance(node, ast.Compare):
            ops = {"Eq": "==", "NotEq": "!=", "Lt": "<", "LtE": "<=", "Gt": ">", "GtE": ">="}
            parts = []
            cur = node.left
            for op, comp in zip(node.ops, node.comparators):
                sym = ops.get(type(op).__name__)
                if sym is None:
                    raise ValueError("unsupported comparison")
                parts.append(f"({self.expr(cur)} {sym} {self.expr(comp)})")
                cur = comp
            return "(" + " && ".join(parts) + ")"
        if isinstance(node, ast.IfExp):
            if self.language == "rust":
                return f"if {self.expr(node.test)} {{ {self.expr(node.body)} }} else {{ {self.expr(node.orelse)} }}"
            raise ValueError("ternary expression unsupported in Go; use if statement")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            args = ", ".join(self.expr(a) for a in node.args)
            return f"{node.func.id}({args})"
        raise ValueError(f"unsupported expression: {type(node).__name__}")

    def statements(self, body: list[ast.stmt]) -> list[str]:
        lines: list[str] = []
        for stmt in body:
            if isinstance(stmt, ast.Return):
                lines.append(f"return {self.expr(stmt.value)};")
            elif isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                name = stmt.targets[0].id
                value = self.expr(stmt.value)
                if self.language == "rust":
                    lines.append(f"let {name} = {value};")
                else:
                    lines.append(f"{name} := {value}" if name not in self.declared else f"{name} = {value}")
                    self.declared.add(name)
            elif isinstance(stmt, ast.If):
                cond = self.expr(stmt.test)
                inner = self.statements(stmt.body)
                if self.language == "rust":
                    lines.append(f"if {cond} {{ " + " ".join(inner) + " }")
                else:
                    lines.append(f"if {cond} {{")
                    lines.extend("    " + l for l in inner)
                    lines.append("}")
                if stmt.orelse:
                    lines.append("else {" if self.language == "go" else "} else {")
                    lines.extend(("    " + l if self.language == "go" else l) for l in self.statements(stmt.orelse))
                    lines.append("}")
            elif isinstance(stmt, ast.Pass):
                continue
            else:
                raise ValueError(f"unsupported statement: {type(stmt).__name__}")
        return lines

    declared: set[str] = set()


def _rust_source(funcs: list[ast.FunctionDef]) -> str:
    parts = ["use std::io::{self, BufRead};", ""]
    for fn in funcs:
        t = _Translator("rust", _infer_float(fn))
        t.declared = {a.arg for a in fn.args.args}
        params = ", ".join(f"{a.arg}: {t.type_name()}" for a in fn.args.args)
        body = t.statements(fn.body)
        body = body or [f"return 0;"]
        parts.append(f"pub fn {fn.name}({params}) -> {t.type_name()} {{")
        parts.extend("    " + line for line in body)
        parts.append("}")
        parts.append("")
    names = ", ".join(f'"{fn.name}"' for fn in funcs)
    parts.extend([
        "fn parse_arg(s: &str) -> f64 { s.trim().parse::<f64>().unwrap_or(0.0) }",
        "fn main() {",
        "    let stdin = io::stdin();",
        "    let fns: Vec<&str> = vec![" + names + "];",
        "    for line in stdin.lock().lines() {",
        "        let line = match line { Ok(l) => l, Err(_) => break };",
        "        if line.trim().is_empty() { continue; }",
        "        let fn_key = line.find(\"\\\"fn\\\"\").unwrap_or(0);",
        "        let colon = line[fn_key..].find(':').map(|i| fn_key + i + 1).unwrap_or(fn_key);",
        "        let q1 = line[colon..].find('\"').map(|i| colon + i + 1).unwrap_or(colon);",
        "        let q2 = line[q1..].find('\"').map(|i| q1 + i).unwrap_or(line.len());",
        "        let name = &line[q1..q2.max(q1)];",
        "        let args_str = if let (Some(a), Some(b)) = (line.find('['), line.find(']')) {",
        "            if b > a { &line[a + 1..b] } else { \"\" }",
        "        } else { \"\" };",
        "        let args: Vec<f64> = args_str.split(',').filter(|s| !s.trim().is_empty()).map(parse_arg).collect();",
    ])
    for fn in funcs:
        t = _Translator("rust", _infer_float(fn))
        call_args = ", ".join(f"args[{i}] as {t.type_name()}" for i in range(len(fn.args.args)))
        parts.append(f'        if name == "{fn.name}" {{')
        parts.append('            println!("{{\\"result\\":{}}}", ' + f'{fn.name}({call_args}));')
        parts.append("            continue;")
        parts.append("        }")
    parts.extend([
        '        println!("{{\\"error\\":\\"unknown function\\"}}");',
        "    }",
        "}",
    ])
    return "\n".join(parts) + "\n"


def _go_source(funcs: list[ast.FunctionDef]) -> str:
    parts = [
        "package main",
        "",
        'import ("bufio"; "fmt"; "os"; "strconv"; "strings")',
        "",
    ]
    for fn in funcs:
        t = _Translator("go", _infer_float(fn))
        t.declared = {a.arg for a in fn.args.args}
        params = ", ".join(f"{a.arg} {t.type_name()}" for a in fn.args.args)
        body = t.statements(fn.body)
        body = ["return 0"] if not body else body
        parts.append(f"func {fn.name}({params}) {t.type_name()} {{")
        parts.extend("    " + line for line in body)
        parts.append("}")
        parts.append("")
    parts.extend([
        "func extractArgs(s string) []float64 {",
        "    a := strings.Index(s, \"[\")",
        "    b := strings.Index(s, \"]\")",
        "    if a < 0 || b <= a { return nil }",
        "    out := []float64{}",
        "    for _, p := range strings.Split(s[a+1:b], \",\") {",
        "        p = strings.TrimSpace(p)",
        "        if p == \"\" { continue }",
        "        v, err := strconv.ParseFloat(p, 64)",
        "        if err == nil { out = append(out, v) }",
        "    }",
        "    return out",
        "}",
        "func extractName(s string) string {",
        "    a := strings.Index(s, `\"fn\"`)",
        "    if a < 0 { return \"\" }",
        "    c := strings.Index(s[a:], \":\")",
        "    if c < 0 { return \"\" }",
        "    a += c + 1",
        "    q := strings.Index(s[a:], `\"`)",
        "    if q < 0 { return \"\" }",
        "    a += q + 1",
        "    b := strings.Index(s[a:], `\"`)",
        "    if b < 0 { return \"\" }",
        "    return s[a : a+b]",
        "}",
        "func main() {",
        "    scanner := bufio.NewScanner(os.Stdin)",
        "    for scanner.Scan() {",
        "        line := strings.TrimSpace(scanner.Text())",
        "        if line == \"\" { continue }",
        "        name := extractName(line)",
        "        args := extractArgs(line)",
    ])
    for fn in funcs:
        t = _Translator("go", _infer_float(fn))
        call_args = ", ".join(f"{t.type_name()}(args[{i}])" for i in range(len(fn.args.args)))
        parts.append(f'        if name == "{fn.name}" && len(args) >= {len(fn.args.args)} {{')
        parts.append(f'            fmt.Printf("{{\\"result\\":%v}}\\n", {fn.name}({call_args}))')
        parts.append("            continue")
        parts.append("        }")
    parts.extend([
        '        fmt.Println(`{"error":"unknown function"}`)',
        "    }",
        "}",
    ])
    return "\n".join(parts) + "\n"


def deterministic_migration(context: MigrationContext) -> list[GeneratedFile]:
    """Template-based AST translation of pure numeric Python functions to Rust/Go."""
    funcs: list[ast.FunctionDef] = []
    errors: list[str] = []
    for sf in context.source_files:
        if not sf.path.endswith(".py"):
            continue
        try:
            tree = ast.parse(sf.content)
        except SyntaxError as exc:
            errors.append(f"{sf.path}: {exc}")
            continue
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                try:
                    _Translator(context.target, _infer_float(node)).statements(node.body)
                    funcs.append(node)
                except ValueError as exc:
                    errors.append(f"{sf.path}:{node.name}: {exc}")
    if not funcs:
        raise MigrationError(
            "deterministic migration found no translatable pure numeric functions "
            + ("; errors: " + "; ".join(errors) if errors else "")
        )
    if context.target == "rust":
        return [
            GeneratedFile(
                path="Cargo.toml", language="rust", role=FileRole.CONFIG,
                content='[package]\nname = "migrated_component"\nversion = "0.1.0"\nedition = "2021"\n',
            ),
            GeneratedFile(path="src/main.rs", language="rust", role=FileRole.MIGRATED, content=_rust_source(funcs)),
        ]
    if context.target == "go":
        return [
            GeneratedFile(path="go.mod", language="go", role=FileRole.CONFIG, content="module migrated_component\n\ngo 1.22\n"),
            GeneratedFile(path="main.go", language="go", role=FileRole.MIGRATED, content=_go_source(funcs)),
        ]
    raise MigrationError(f"deterministic migration unsupported for {context.target}")
