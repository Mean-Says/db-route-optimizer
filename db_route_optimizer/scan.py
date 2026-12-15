#!/usr/bin/env python3
"""Static scan for backend/database mistakes that AI assistants (and humans) often ship.

Each rule maps to an entry in references/ai-backend-mistakes.md (same ID). The scan is a
first pass: it points at lines worth a look. It does not prove anything. Prove with
`dbro-querycount`, `dbro-explain` and `dbro-bench`.

Python only (stdlib `ast`, no dependencies). Other stacks: see the "Detect" column of the
catalog, which lists the stack-native way to find each mistake.

Usage:
  dbro-scan app/                       # text report
  dbro-scan app/ --format json         # machine-readable
  dbro-scan app/ --fail-on warning     # exit 1 on warning or error (CI)
  dbro-scan app/ --select Q01,S01      # only these rules
  dbro-scan app/ --ignore A01          # skip rules

Silence one line with a trailing comment:  # dbro: ignore[Q01]
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

SEVERITY_ORDER = {"info": 0, "warning": 1, "error": 2}

RULES: dict[str, tuple[str, str]] = {
    "Q01": ("warning", "database call inside a loop (likely N+1); batch it or eager load"),
    "Q03": ("info", "SELECT * fetches every column; list the ones the code uses"),
    "Q08": ("warning", "commit inside a loop (row-by-row writes); one transaction, bulk insert"),
    "S01": ("error", "SQL built with string formatting; use bound parameters"),
    "S03": ("error", "hardcoded secret; read it from the environment or a secret manager"),
    "C03": ("warning", "blocking call inside async def; it stalls the event loop"),
    "C05": ("warning", "HTTP call without a timeout; a slow dependency hangs the worker"),
    "D01": ("warning", "Float column for money; use Numeric/Decimal or integer cents"),
    "D02": ("warning", "naive datetime; pass a timezone (datetime.now(timezone.utc))"),
    "E01": ("warning", "exception swallowed; log it, handle it or let it raise"),
    "M02": ("error", "NOT NULL column added without server_default; fails on a table with rows"),
    "M03": ("info", "index created without CONCURRENTLY; locks writes on a big Postgres table"),
    "A01": ("info", "legacy session.query() API; SQLAlchemy 2.x style is select() + execute"),
}

_DB_CALLS_ALWAYS = {"execute", "scalars", "scalar", "fetchall", "fetchone", "executemany", "query"}
# MongoDB (pymongo/motor) calls whose names don't collide with common str/list methods
_DB_CALLS_MONGO = {"find_one", "count_documents", "aggregate", "insert_one", "update_one",
                   "replace_one", "delete_one", "find_one_and_update"}
_DB_CALLS_ON_MANAGER = {"get", "filter", "filter_by", "exclude", "first", "all", "count", "exists"}
_HTTP_LIBS = {"requests", "httpx"}
_HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "request"}
_BLOCKING_IN_ASYNC = {("time", "sleep"), ("requests", None), ("urllib", None)}
_SECRET_NAME = re.compile(r"(passw(or)?d|secret|api[_-]?key|token|private[_-]?key)", re.I)
# names that mention "token"/"secret" but hold a name, a path or a setting, not the secret itself
_NOT_A_SECRET_NAME = re.compile(
    r"(_name|_header|_model|_method|_charset|_dir|_path|_file|_url|_cookie|_type|_field|_prefix|"
    r"_suffix|_pattern|_regex|_format|_key_name|_env|_var|_message|_msg|_error|_kind|_claim|"
    r"_audience|_issuer|_setting|_subject|_template|_description|_filename|_version|_uri|"
    r"_resource|_action|_salt|_redis_key)$|^(censor|module|err|invalid|missing)_|tokeniz",
    re.I,
)
# values shaped like an identifier, header, dotted path, file path, mask or template
_NOT_A_SECRET_VALUE = re.compile(
    r"^(/|[\w.-]+\.[A-Z]\w+$|X-[\w-]+$|\*+|.*\{\w*\})"
)
# values that name a thing instead of being the secret: event/enum slugs without digits
# ("password_reset", "api.auth-token.events"), env/setting names ("SLACK_CLIENT_SECRET"),
# labels ("SecretMultiline"), messages with spaces, URIs without credentials, templates, files
_IDENTIFIER_VALUE = re.compile(
    r"^([a-z][a-z0-9]*([_.:@-][a-z0-9]+)+|[A-Z][A-Z0-9_]+|([A-Z][a-z]+)+)$"
)
_NAMED_VALUE = re.compile(
    r"\s|\{\{.*\}\}|^[a-z][\w+.-]*:[^@]*$|\.(html|txt|conf|cfg|json|ya?ml|ini|pem|crt|key)$",
    re.I,
)
# a line the author already reviewed for the same problem with ruff/bandit stays quiet
_EQUIVALENT_NOQA = {
    "S03": re.compile(r"#\s*noqa:?[^#\n]*\bS10[5-7]\b"),
    "S01": re.compile(r"#\s*noqa:?[^#\n]*\bS608\b"),
    "Q03": re.compile(r"#\s*noqa:?[^#\n]*\bS608\b"),
    "C05": re.compile(r"#\s*noqa:?[^#\n]*\bS113\b"),
}
_SQL_STRING_START = re.compile(r"^\s*\(*\s*(select|with|exists)\b", re.I)


def _names_not_holds_secret(v: str) -> bool:
    if _NAMED_VALUE.search(v):
        return True
    return bool(_IDENTIFIER_VALUE.match(v)) and not re.search(r"\d", v)


_MONEY_NAME = re.compile(r"(price|amount|total|balance|cost|fee|money|salary|valor|preco|saldo)", re.I)
_SQL_START = re.compile(r"^\s*(select|insert|update|delete|with)\b", re.I)
_SQL_ANYWHERE = re.compile(
    r"\b(select\b.+\bfrom|insert\s+into|update\b.+\bset|delete\s+from|where\b|order\s+by)\b",
    re.I | re.S,
)
# receivers for .text()/.raw() that are SQL builders, not e.g. matplotlib's ax.text()
_SQL_TEXT_RECEIVERS = {"", "sa", "sqlalchemy", "sql", "objects"}
_IGNORE = re.compile(r"#\s*dbro:\s*ignore\[([A-Z0-9, ]+)\]")


@dataclass
class Finding:
    rule: str
    severity: str
    path: str
    line: int
    col: int
    message: str
    code: str


def _dotted(node: ast.AST) -> list[str]:
    """`a.b.c` -> ["a", "b", "c"]; calls in the chain are walked through."""
    parts: list[str] = []
    while True:
        if isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        elif isinstance(node, ast.Call):
            node = node.func
        elif isinstance(node, ast.Name):
            parts.append(node.id)
            break
        else:
            break
    return list(reversed(parts))


def _has_string_literal(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str)
    if isinstance(node, ast.JoinedStr):
        return True
    if isinstance(node, ast.BinOp):
        return _has_string_literal(node.left) or _has_string_literal(node.right)
    return False


def _is_formatted_string(node: ast.AST) -> bool:
    if isinstance(node, ast.JoinedStr):
        return any(isinstance(v, ast.FormattedValue) for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mod, ast.Add)):
        # `a + b` on numbers (e.g. plot coordinates) is not a string being built
        return _has_string_literal(node)
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "format"
    ):
        return True
    return False


def _string_head(node: ast.AST) -> str:
    """Best effort: the literal text at the start of a (possibly formatted) string."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value for v in node.values if isinstance(v, ast.Constant))
    if isinstance(node, ast.BinOp):
        return _string_head(node.left)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        return _string_head(node.func.value)
    return ""


class _Visitor(ast.NodeVisitor):
    def __init__(self, path: str, lines: list[str]):
        self.path = path
        self.lines = lines
        self.findings: list[Finding] = []
        self.loop_depth = 0
        self.subquery_depth = 0  # inside Exists(...)/Subquery(...): builds SQL, runs nothing
        self.async_depth = 0
        self._awaited: set[int] = set()

    # ---- helpers -----------------------------------------------------------------------
    def _line(self, node: ast.AST) -> str:
        start = getattr(node, "lineno", 0)
        end = getattr(node, "end_lineno", start) or start
        return "\n".join(self.lines[max(start - 1, 0) : end])

    def _add(self, rule: str, node: ast.AST, detail: str = ""):
        line = getattr(node, "lineno", 0)
        src = self.lines[line - 1] if 0 < line <= len(self.lines) else ""
        m = _IGNORE.search(src)
        if m and rule in {r.strip() for r in m.group(1).split(",")}:
            return
        if rule in _EQUIVALENT_NOQA and _EQUIVALENT_NOQA[rule].search(self._line(node)):
            return
        sev, msg = RULES[rule]
        self.findings.append(
            Finding(
                rule=rule,
                severity=sev,
                path=self.path,
                line=line,
                col=getattr(node, "col_offset", 0) + 1,
                message=msg + (f" ({detail})" if detail else ""),
                code=src.strip(),
            )
        )

    def _in_loop(self, body_nodes):
        self.loop_depth += 1
        for n in body_nodes:
            self.visit(n)
        self.loop_depth -= 1

    # ---- scopes ------------------------------------------------------------------------
    def visit_For(self, node):
        self.visit(node.iter)
        self.visit(node.target)
        self._in_loop(node.body)
        for n in node.orelse:
            self.visit(n)

    visit_AsyncFor = visit_For

    def visit_While(self, node):
        # `while` is how batch/keyset loops are written (one query per batch, not per row),
        # so it does not count as the "for each row" shape of an N+1.
        self.generic_visit(node)

    def _visit_comp(self, node):
        for gen in node.generators:
            self.visit(gen.iter)
        self.loop_depth += 1
        for gen in node.generators:
            for cond in gen.ifs:
                self.visit(cond)
        for attr in ("elt", "key", "value"):
            if hasattr(node, attr):
                self.visit(getattr(node, attr))
        self.loop_depth -= 1

    visit_ListComp = visit_SetComp = visit_GeneratorExp = visit_DictComp = _visit_comp

    def visit_Lambda(self, node: ast.Lambda):
        # `lambda x: Op(x).execute()` hands the coroutine to the caller, which awaits it
        if isinstance(node.body, ast.Call):
            self._awaited.add(id(node.body))
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node):
        self.async_depth += 1
        saved = self.loop_depth
        self.loop_depth = 0
        self.generic_visit(node)
        self.loop_depth = saved
        self.async_depth -= 1

    def visit_FunctionDef(self, node):
        saved_async, saved_loop = self.async_depth, self.loop_depth
        self.async_depth, self.loop_depth = 0, 0
        self.generic_visit(node)
        self.async_depth, self.loop_depth = saved_async, saved_loop

    def visit_Await(self, node):
        if isinstance(node.value, ast.Call):
            self._awaited.add(id(node.value))
        self.generic_visit(node)

    # ---- rules on calls ------------------------------------------------------------------
    def visit_Call(self, node: ast.Call):
        chain = _dotted(node.func)
        name = chain[-1] if chain else ""
        receiver = [c.lower() for c in chain[:-1]]

        # Q01: database call inside a loop
        if self.loop_depth and name:
            if name in _DB_CALLS_ALWAYS and receiver:
                self._add("Q01", node, f".{name}() in a loop")
            elif name in _DB_CALLS_MONGO and receiver:
                self._add("Q01", node, f".{name}() in a loop")
            elif (
                name in _DB_CALLS_ON_MANAGER
                and not self.subquery_depth
                # Model.objects / session.query, not a dict or variable named `query`/`objects`
                and any(r in ("objects", "query") for r in receiver[1:])
            ):
                self._add("Q01", node, f".{name}() on a manager/query in a loop")

        # Q08: commit in a loop
        if self.loop_depth and name == "commit" and receiver:
            self._add("Q08", node)

        # S01: formatted SQL passed to execute/text/raw/executescript
        if name in {"execute", "text", "raw", "executescript", "executemany", "exec_driver_sql"}:
            if node.args and _is_formatted_string(node.args[0]):
                head = _string_head(node.args[0])
                sql_like = _SQL_START.search(head) or _SQL_ANYWHERE.search(head)
                sql_builder = name in {"text", "raw", "exec_driver_sql"} and (
                    ".".join(receiver) in _SQL_TEXT_RECEIVERS or name == "exec_driver_sql"
                )
                if sql_like or sql_builder:
                    self._add("S01", node, f"{name}(...)")

        # C05: HTTP without timeout
        if chain and chain[0] in _HTTP_LIBS and name in _HTTP_METHODS and len(chain) == 2:
            if not any(kw.arg == "timeout" for kw in node.keywords):
                self._add("C05", node, f"{'.'.join(chain)}()")

        # C03: blocking call in async def
        if self.async_depth and chain:
            head = chain[0]
            if (head, name) in _BLOCKING_IN_ASYNC or (head, None) in _BLOCKING_IN_ASYNC:
                self._add("C03", node, f"{'.'.join(chain)}()")
            elif name in {"execute", "scalars", "commit"} and receiver and id(node) not in self._awaited:
                self._add("C03", node, f"sync .{name}() not awaited")

        # D02: naive datetime
        if chain[-2:] in (["datetime", "now"], ["datetime", "utcnow"]):
            if name == "utcnow" or not (node.args or node.keywords):
                self._add("D02", node, f"{'.'.join(chain)}()")

        # M02 / M03: Alembic operations
        if chain[:1] == ["op"]:
            if name == "add_column" and len(node.args) >= 2:
                col = node.args[1]
                if isinstance(col, ast.Call):
                    kws = {kw.arg: kw.value for kw in col.keywords}
                    nn = kws.get("nullable")
                    if (
                        isinstance(nn, ast.Constant)
                        and nn.value is False
                        and "server_default" not in kws
                    ):
                        self._add("M02", node)
            if name == "create_index":
                kws = {kw.arg for kw in node.keywords}
                if "postgresql_concurrently" not in kws:
                    self._add("M03", node)

        # A01: legacy query API
        if name == "query" and receiver and receiver[-1] in ("session", "db", "s"):
            self._add("A01", node)

        # D01: Float money columns, e.g. price = Column(Float) / mapped_column(Float)
        lazy = name in ("Exists", "Subquery", "OuterRef")
        self.subquery_depth += lazy
        self.generic_visit(node)
        self.subquery_depth -= lazy

    # ---- rules on assignments ------------------------------------------------------------
    def _targets_names(self, targets) -> list[str]:
        out = []
        for t in targets:
            if isinstance(t, ast.Name):
                out.append(t.id)
            elif isinstance(t, ast.Attribute):
                out.append(t.attr)
        return out

    def _check_assignment(self, names: list[str], value: ast.AST | None, node: ast.AST):
        if value is None:
            return
        # S03: hardcoded secret
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            secret_names = [
                n for n in names if _SECRET_NAME.search(n) and not _NOT_A_SECRET_NAME.search(n)
            ]
            v = value.value
            if (
                secret_names
                and len(v) >= 8
                and not _NOT_A_SECRET_VALUE.match(v)
                and not _names_not_holds_secret(v)
            ):
                if not v.startswith(("${", "<", "changeme", "your-")):
                    self._add("S03", node, ", ".join(names))
        # D01: Float for money
        if isinstance(value, ast.Call) and any(_MONEY_NAME.search(n) for n in names):
            fn = _dotted(value.func)
            if fn and fn[-1] in ("Column", "mapped_column"):
                for a in value.args:
                    if _dotted(a)[-1:] == ["Float"] or (
                        isinstance(a, ast.Call) and _dotted(a.func)[-1:] == ["Float"]
                    ):
                        self._add("D01", node, ", ".join(names))

    def visit_Assign(self, node: ast.Assign):
        self._check_assignment(self._targets_names(node.targets), node.value, node)
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign):
        self._check_assignment(self._targets_names([node.target]), node.value, node)
        self.generic_visit(node)

    # ---- rules on literals and handlers --------------------------------------------------
    def visit_Expr(self, node: ast.Expr):
        # a bare string statement is a docstring or a comment, not a query
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            return
        self.generic_visit(node)

    def visit_Constant(self, node: ast.Constant):
        v = node.value
        if (
            isinstance(v, str)
            and _SQL_STRING_START.match(v)
            and re.search(r"\bselect\s+\*\s+from\b", v, re.I)
        ):
            self._add("Q03", node)

    def visit_ExceptHandler(self, node: ast.ExceptHandler):
        broad = node.type is None or (
            isinstance(node.type, ast.Name) and node.type.id in ("Exception", "BaseException")
        )
        trivial = all(
            isinstance(s, (ast.Pass, ast.Continue))
            or (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))
            for s in node.body
        )
        if broad and trivial:
            self._add("E01", node)
        self.generic_visit(node)


def scan_source(source: str, path: str = "<string>") -> list[Finding]:
    tree = ast.parse(source, filename=path)
    v = _Visitor(path, source.splitlines())
    v.visit(tree)
    unique: dict[tuple[str, int, str], Finding] = {}
    for f in v.findings:
        unique.setdefault((f.path, f.line, f.rule), f)
    return sorted(unique.values(), key=lambda f: (f.path, f.line, f.rule))


def iter_python_files(paths: list[str]):
    skip = {".venv", "venv", "node_modules", ".git", "__pycache__", "site-packages", "build", "dist"}
    for p in paths:
        path = Path(p)
        if path.is_file() and path.suffix == ".py":
            yield path
        elif path.is_dir():
            for f in sorted(path.rglob("*.py")):
                rel = f.relative_to(path).parts
                if not any(part in skip or part.startswith(".") for part in rel):
                    yield f


def scan_paths(paths: list[str]) -> tuple[list[Finding], list[str]]:
    findings: list[Finding] = []
    errors: list[str] = []
    for f in iter_python_files(paths):
        try:
            findings.extend(scan_source(f.read_text(encoding="utf-8"), str(f)))
        except (SyntaxError, UnicodeDecodeError) as exc:
            errors.append(f"{f}: could not parse ({exc.__class__.__name__})")
    return findings, errors


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        description="Scan Python code for common backend/database mistakes (see references/ai-backend-mistakes.md)."
    )
    p.add_argument("paths", nargs="+")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--fail-on", choices=["info", "warning", "error", "never"], default="error")
    p.add_argument("--select", help="comma-separated rule IDs to keep")
    p.add_argument("--ignore", help="comma-separated rule IDs to drop")
    p.add_argument("--list-rules", action="store_true", help="print the rules and exit")
    args = p.parse_args(argv)

    if args.list_rules:
        for rid, (sev, msg) in RULES.items():
            print(f"{rid}  {sev:<7}  {msg}")
        return 0

    findings, errors = scan_paths(args.paths)
    if args.select:
        keep = {r.strip() for r in args.select.split(",")}
        findings = [f for f in findings if f.rule in keep]
    if args.ignore:
        drop = {r.strip() for r in args.ignore.split(",")}
        findings = [f for f in findings if f.rule not in drop]

    if args.format == "json":
        print(json.dumps({"findings": [asdict(f) for f in findings], "errors": errors}, indent=2))
    else:
        for f in findings:
            print(f"{f.path}:{f.line}:{f.col}  {f.rule}  {f.severity:<7}  {f.message}")
            if f.code:
                print(f"    {f.code}")
        for e in errors:
            print(f"! {e}", file=sys.stderr)
        counts = {s: sum(1 for f in findings if f.severity == s) for s in SEVERITY_ORDER}
        print(
            f"\n{len(findings)} finding(s): {counts['error']} error, {counts['warning']} warning, "
            f"{counts['info']} info. Catalog: references/ai-backend-mistakes.md"
        )

    if args.fail_on == "never":
        return 0
    threshold = SEVERITY_ORDER[args.fail_on]
    return 1 if any(SEVERITY_ORDER[f.severity] >= threshold for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
