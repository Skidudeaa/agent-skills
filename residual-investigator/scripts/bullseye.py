#!/usr/bin/env python3
from __future__ import annotations

import argparse
import ast
import bisect
import datetime as dt
import fnmatch
import json
import math
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable, Sequence

VERSION = "1.0.2"
SCHEMA_VERSION = 1


class BullseyeError(RuntimeError):
    """Raised for an invalid repository, input artifact, or unsupported analysis state."""


@dataclass
class GitHistory:
    commits: set[str] = field(default_factory=set)
    authors: set[str] = field(default_factory=set)
    lines_changed: int = 0
    first_timestamp: int | None = None
    last_timestamp: int | None = None

    @property
    def commit_count(self) -> int:
        return len(self.commits)

    @property
    def author_count(self) -> int:
        return len(self.authors)


@dataclass(frozen=True)
class Boundary:
    line: int
    category: str
    label: str
    confidence: str


@dataclass(frozen=True)
class HandlerRegion:
    kind: str
    start_line: int
    end_line: int


@dataclass
class FunctionStatic:
    qualname: str
    start_line: int
    end_line: int
    is_async: bool
    boundaries: list[Boundary] = field(default_factory=list)
    await_lines: list[int] = field(default_factory=list)
    handlers: list[HandlerRegion] = field(default_factory=list)
    raise_lines: list[int] = field(default_factory=list)


@dataclass
class StaticFile:
    path: str
    line_count: int
    functions: list[FunctionStatic]


@dataclass(frozen=True)
class CoverageRegion:
    executed_lines: frozenset[int]
    missing_lines: frozenset[int]
    excluded_lines: frozenset[int]
    executed_branches: tuple[tuple[int, int], ...]
    missing_branches: tuple[tuple[int, int], ...]
    num_statements: int
    num_branches: int


@dataclass
class CoverageFile:
    path: str
    file_region: CoverageRegion
    functions: dict[str, CoverageRegion]


@dataclass
class Candidate:
    path: str
    qualname: str
    start_line: int
    end_line: int
    score: float
    age_percentile: float
    churn_percentile: float
    error_gap: float
    static_surface: float
    age_days: int
    commits: int
    authors: int
    lines_changed: int
    num_statements: int
    missing_lines: int
    num_branches: int
    missing_branches: int
    boundary_count: int
    uncovered_boundaries: int
    await_count: int
    uncovered_awaits: int
    handler_count: int
    fully_uncovered_handlers: int
    partially_uncovered_handlers: int
    boundary_categories: dict[str, int]


@dataclass
class UnmeasuredTarget:
    path: str
    qualname: str
    start_line: int
    end_line: int
    history_surface_hint: float
    static_surface: float
    age_days: int
    commits: int
    authors: int
    lines_changed: int
    boundary_count: int
    await_count: int
    handler_count: int
    boundary_categories: dict[str, int]


DEFAULT_EXCLUDED_SEGMENTS = {
    ".git",
    ".hg",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "generated",
    "node_modules",
    "site-packages",
    "vendor",
    "venv",
}

EXACT_PREFIX_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("httpx.", "network"),
    ("requests.", "network"),
    ("aiohttp.", "network"),
    ("urllib.request.", "network"),
    ("boto3.", "external_service"),
    ("botocore.", "external_service"),
    ("redis.", "external_service"),
    ("pymongo.", "database"),
    ("motor.", "database"),
    ("sqlalchemy.", "database"),
    ("asyncpg.", "database"),
    ("psycopg.", "database"),
    ("psycopg2.", "database"),
    ("sqlite3.", "database"),
    ("subprocess.", "subprocess"),
    ("shutil.", "filesystem"),
    ("json.", "serialization"),
    ("orjson.", "serialization"),
    ("yaml.", "serialization"),
    ("pickle.", "serialization"),
    ("tomllib.", "serialization"),
    ("xml.etree.", "serialization"),
)

DATABASE_METHODS = {
    "begin",
    "commit",
    "connect",
    "execute",
    "executemany",
    "fetchall",
    "fetchmany",
    "fetchone",
    "flush",
    "refresh",
    "rollback",
    "scalar",
    "scalars",
    "stream",
}

FILESYSTEM_METHODS = {
    "chmod",
    "mkdir",
    "open",
    "read_bytes",
    "read_text",
    "rename",
    "replace",
    "rmdir",
    "stat",
    "touch",
    "unlink",
    "write_bytes",
    "write_text",
}

HTTP_METHODS = {"delete", "get", "head", "options", "patch", "post", "put", "request", "send"}
HTTP_BASE_HINTS = {"api", "client", "http", "http_client", "session", "transport"}
OS_FALLIBLE_NAMES = {
    "os.listdir",
    "os.makedirs",
    "os.mkdir",
    "os.open",
    "os.remove",
    "os.rename",
    "os.replace",
    "os.rmdir",
    "os.scandir",
    "os.stat",
    "os.unlink",
}
SERIALIZATION_EXACT_NAMES = {
    "json.dump",
    "json.dumps",
    "json.load",
    "json.loads",
    "orjson.dumps",
    "orjson.loads",
    "pickle.dump",
    "pickle.dumps",
    "pickle.load",
    "pickle.loads",
    "tomllib.load",
    "tomllib.loads",
    "yaml.full_load",
    "yaml.load",
    "yaml.safe_load",
}
SUBPROCESS_EXACT_NAMES = {
    "os.system",
    "subprocess.Popen",
    "subprocess.call",
    "subprocess.check_call",
    "subprocess.check_output",
    "subprocess.run",
}


def run_git(repo: Path, args: Sequence[str], *, text: bool = True) -> str | bytes:
    command = ["git", "-c", "core.quotepath=false", "-C", str(repo), *args]
    completed = subprocess.run(command, capture_output=True, text=text, check=False)
    if completed.returncode != 0:
        stderr = completed.stderr if text else completed.stderr.decode("utf-8", errors="replace")
        raise BullseyeError(f"git command failed ({completed.returncode}): {' '.join(command)}\n{stderr.strip()}")
    return completed.stdout


def resolve_repo(path: Path) -> Path:
    candidate = path.expanduser().resolve()
    output = run_git(candidate, ["rev-parse", "--show-toplevel"])
    assert isinstance(output, str)
    return Path(output.strip()).resolve()


def git_head(repo: Path) -> str:
    output = run_git(repo, ["rev-parse", "HEAD"])
    assert isinstance(output, str)
    return output.strip()


def git_dirty_paths(repo: Path) -> list[str]:
    output = run_git(repo, ["status", "--porcelain=v1", "--untracked-files=no"])
    assert isinstance(output, str)
    paths: list[str] = []
    for line in output.splitlines():
        if not line:
            continue
        path = line[3:] if len(line) >= 4 else line
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        paths.append(path)
    return paths


def tracked_python_files(repo: Path) -> list[str]:
    output = run_git(repo, ["ls-files", "-z", "--", "*.py"], text=False)
    assert isinstance(output, bytes)
    paths = [part.decode("utf-8", errors="strict") for part in output.split(b"\0") if part]
    return sorted(PurePosixPath(path).as_posix() for path in paths)


def is_test_path(path: str) -> bool:
    p = PurePosixPath(path)
    lowered_parts = {part.lower() for part in p.parts}
    name = p.name.lower()
    return bool(lowered_parts & {"test", "tests"}) or name.startswith("test_") or name.endswith("_test.py")


def should_include_path(path: str, *, include_tests: bool, exclude_globs: Sequence[str]) -> bool:
    p = PurePosixPath(path)
    if any(part in DEFAULT_EXCLUDED_SEGMENTS for part in p.parts):
        return False
    if not include_tests and is_test_path(path):
        return False
    if any(fnmatch.fnmatch(path, pattern) for pattern in exclude_globs):
        return False
    return True


def parse_git_history(repo: Path, tracked_paths: set[str]) -> dict[str, GitHistory]:
    output = run_git(
        repo,
        [
            "log",
            "--no-merges",
            "--no-renames",
            "--format=@@@%H%x09%at%x09%aN",
            "--numstat",
            "--",
            "*.py",
        ],
    )
    assert isinstance(output, str)
    history: dict[str, GitHistory] = {path: GitHistory() for path in tracked_paths}
    current_sha: str | None = None
    current_timestamp: int | None = None
    current_author: str | None = None

    for raw_line in output.splitlines():
        line = raw_line.rstrip("\n")
        if line.startswith("@@@"):
            parts = line[3:].split("\t", 2)
            if len(parts) != 3:
                raise BullseyeError(f"unexpected git log marker: {line!r}")
            current_sha, timestamp_text, current_author = parts
            try:
                current_timestamp = int(timestamp_text)
            except ValueError as exc:
                raise BullseyeError(f"invalid git timestamp in marker: {line!r}") from exc
            continue
        if not line or current_sha is None or current_timestamp is None or current_author is None:
            continue
        parts = line.split("\t", 2)
        if len(parts) != 3:
            continue
        added_text, deleted_text, path = parts
        path = PurePosixPath(path).as_posix()
        if path not in tracked_paths:
            continue
        item = history[path]
        item.commits.add(current_sha)
        item.authors.add(current_author)
        if added_text.isdigit() and deleted_text.isdigit():
            item.lines_changed += int(added_text) + int(deleted_text)
        if item.first_timestamp is None or current_timestamp < item.first_timestamp:
            item.first_timestamp = current_timestamp
        if item.last_timestamp is None or current_timestamp > item.last_timestamp:
            item.last_timestamp = current_timestamp
    return history


def dotted_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = dotted_name(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return None


def collect_import_aliases(tree: ast.AST) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    aliases[alias.asname] = alias.name
                else:
                    top_level = alias.name.split(".", 1)[0]
                    aliases[top_level] = top_level
        elif isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                if alias.name == "*":
                    continue
                local = alias.asname or alias.name
                aliases[local] = f"{node.module}.{alias.name}"
    return aliases


def resolve_alias(name: str, aliases: dict[str, str]) -> str:
    first, separator, remainder = name.partition(".")
    replacement = aliases.get(first)
    if replacement is None:
        return name
    return replacement if not separator else f"{replacement}.{remainder}"


def classify_call(name: str, aliases: dict[str, str]) -> tuple[str, str] | None:
    resolved = resolve_alias(name, aliases)
    if resolved == "open":
        return "filesystem", "exact"
    if resolved in OS_FALLIBLE_NAMES:
        return "filesystem", "exact"
    if resolved in SERIALIZATION_EXACT_NAMES:
        return "serialization", "exact"
    if resolved in SUBPROCESS_EXACT_NAMES:
        return "subprocess", "exact"
    for prefix, category in EXACT_PREFIX_CATEGORIES:
        if resolved.startswith(prefix):
            return category, "exact"

    method = resolved.rsplit(".", 1)[-1]
    if method in DATABASE_METHODS and "." in resolved:
        return "database", "heuristic"
    if method in FILESYSTEM_METHODS and "." in resolved:
        return "filesystem", "heuristic"
    if method in HTTP_METHODS and "." in resolved:
        base = resolved.rsplit(".", 1)[0].lower()
        tokens = set(base.replace("-", "_").split("."))
        if tokens & HTTP_BASE_HINTS or any(token.endswith("_client") for token in tokens):
            return "network", "heuristic"
    if method in {"model_validate", "model_validate_json", "parse_obj", "parse_raw"}:
        return "serialization", "heuristic"
    if method in {"acquire", "release", "wait", "wait_for"} and "." in resolved:
        return "concurrency", "heuristic"
    if method in {"publish", "enqueue", "send_message"} and "." in resolved:
        return "external_service", "heuristic"
    return None


class StaticVisitor(ast.NodeVisitor):
    def __init__(self, *, aliases: dict[str, str], line_count: int) -> None:
        self.aliases = aliases
        self.class_stack: list[str] = []
        self.function_stack: list[FunctionStatic] = []
        self.module = FunctionStatic("<module>", 1, max(1, line_count), False)
        self.functions: list[FunctionStatic] = [self.module]

    @property
    def current(self) -> FunctionStatic:
        return self.function_stack[-1] if self.function_stack else self.module

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef, *, is_async: bool) -> None:
        scope = [*self.class_stack, *(item.qualname.split(".")[-1] for item in self.function_stack), node.name]
        qualname = ".".join(scope)
        end_line = getattr(node, "end_lineno", None) or node.lineno
        item = FunctionStatic(qualname, node.lineno, end_line, is_async)
        self.functions.append(item)

        for decorator in node.decorator_list:
            self.visit(decorator)
        for default in [*node.args.defaults, *node.args.kw_defaults]:
            if default is not None:
                self.visit(default)
        if node.returns is not None:
            self.visit(node.returns)

        self.function_stack.append(item)
        for statement in node.body:
            self.visit(statement)
        self.function_stack.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node, is_async=False)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node, is_async=True)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        for decorator in node.decorator_list:
            self.visit(decorator)
        for base in node.bases:
            self.visit(base)
        for keyword in node.keywords:
            self.visit(keyword)
        self.class_stack.append(node.name)
        for statement in node.body:
            self.visit(statement)
        self.class_stack.pop()

    def visit_Call(self, node: ast.Call) -> None:
        name = dotted_name(node.func)
        if name:
            classification = classify_call(name, self.aliases)
            if classification:
                category, confidence = classification
                self.current.boundaries.append(Boundary(node.lineno, category, resolve_alias(name, self.aliases), confidence))
        self.generic_visit(node)

    def visit_Await(self, node: ast.Await) -> None:
        self.current.await_lines.append(node.lineno)
        self.generic_visit(node)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        end_line = getattr(node, "end_lineno", None) or node.lineno
        self.current.handlers.append(HandlerRegion("except", node.lineno, end_line))
        self.generic_visit(node)

    def visit_Try(self, node: ast.Try) -> None:
        if node.finalbody:
            start_line = node.finalbody[0].lineno
            end_line = getattr(node.finalbody[-1], "end_lineno", None) or node.finalbody[-1].lineno
            self.current.handlers.append(HandlerRegion("finally", start_line, end_line))
        self.generic_visit(node)

    def visit_TryStar(self, node: ast.TryStar) -> None:
        if node.finalbody:
            start_line = node.finalbody[0].lineno
            end_line = getattr(node.finalbody[-1], "end_lineno", None) or node.finalbody[-1].lineno
            self.current.handlers.append(HandlerRegion("finally", start_line, end_line))
        self.generic_visit(node)

    def visit_Raise(self, node: ast.Raise) -> None:
        self.current.raise_lines.append(node.lineno)
        self.generic_visit(node)


def parse_static_file(repo: Path, relative_path: str) -> StaticFile:
    absolute_path = repo / relative_path
    try:
        source = absolute_path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise BullseyeError(f"Python source is not UTF-8: {relative_path}") from exc
    try:
        # No type_comments: Bullseye never reads them, and with them on, an ordinary prose comment that starts
        # with "# type:" becomes a SyntaxError that aborts the whole ranking (observed on a real repo).
        tree = ast.parse(source, filename=relative_path)
    except SyntaxError as exc:
        location = f"{relative_path}:{exc.lineno or '?'}:{exc.offset or '?'}"
        raise BullseyeError(f"cannot parse {location}: {exc.msg}") from exc
    line_count = source.count("\n") + 1
    visitor = StaticVisitor(aliases=collect_import_aliases(tree), line_count=line_count)
    visitor.visit(tree)
    return StaticFile(relative_path, line_count, visitor.functions)


def int_set(value: Any, *, field_name: str) -> frozenset[int]:
    if value is None:
        return frozenset()
    if not isinstance(value, list) or any(not isinstance(item, int) for item in value):
        raise BullseyeError(f"coverage field {field_name!r} must be a list of integers")
    return frozenset(value)


def branch_pairs(value: Any, *, field_name: str) -> tuple[tuple[int, int], ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise BullseyeError(f"coverage field {field_name!r} must be a list")
    pairs: list[tuple[int, int]] = []
    for item in value:
        if not isinstance(item, list) or len(item) != 2 or any(not isinstance(part, int) for part in item):
            raise BullseyeError(f"coverage field {field_name!r} contains an invalid branch pair: {item!r}")
        pairs.append((item[0], item[1]))
    return tuple(pairs)


def summary_int(summary: Any, key: str, default: int) -> int:
    if summary is None:
        return default
    if not isinstance(summary, dict):
        raise BullseyeError("coverage summary must be an object")
    value = summary.get(key, default)
    if not isinstance(value, int):
        raise BullseyeError(f"coverage summary field {key!r} must be an integer")
    return value


def parse_coverage_region(raw: Any, *, label: str) -> CoverageRegion:
    if not isinstance(raw, dict):
        raise BullseyeError(f"coverage region {label!r} must be an object")
    executed_lines = int_set(raw.get("executed_lines"), field_name=f"{label}.executed_lines")
    missing_lines = int_set(raw.get("missing_lines"), field_name=f"{label}.missing_lines")
    excluded_lines = int_set(raw.get("excluded_lines"), field_name=f"{label}.excluded_lines")
    executed_branches = branch_pairs(raw.get("executed_branches"), field_name=f"{label}.executed_branches")
    missing_branches = branch_pairs(raw.get("missing_branches"), field_name=f"{label}.missing_branches")
    summary = raw.get("summary")
    num_statements = summary_int(summary, "num_statements", len(executed_lines | missing_lines))
    num_branches = summary_int(summary, "num_branches", len(executed_branches) + len(missing_branches))
    return CoverageRegion(
        executed_lines,
        missing_lines,
        excluded_lines,
        executed_branches,
        missing_branches,
        num_statements,
        num_branches,
    )


def normalize_coverage_path(raw_path: str, repo: Path, tracked_paths: set[str]) -> str | None:
    normalized = raw_path.replace("\\", "/")
    candidate = Path(normalized)
    if candidate.is_absolute():
        try:
            normalized = candidate.resolve().relative_to(repo).as_posix()
        except ValueError:
            normalized = candidate.as_posix()
    else:
        normalized = PurePosixPath(normalized).as_posix()
        while normalized.startswith("./"):
            normalized = normalized[2:]
    if normalized in tracked_paths:
        return normalized

    suffix_matches = [path for path in tracked_paths if path == normalized or path.endswith(f"/{normalized}")]
    if len(suffix_matches) == 1:
        return suffix_matches[0]
    if len(suffix_matches) > 1:
        raise BullseyeError(
            f"coverage path {raw_path!r} is ambiguous; it matches: {', '.join(sorted(suffix_matches))}"
        )
    return None


def load_coverage(
    coverage_path: Path,
    *,
    repo: Path,
    tracked_paths: set[str],
    allow_line_only: bool,
) -> tuple[dict[str, CoverageFile], dict[str, Any], list[str]]:
    try:
        payload = json.loads(coverage_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise BullseyeError(f"coverage JSON does not exist: {coverage_path}") from exc
    except json.JSONDecodeError as exc:
        raise BullseyeError(f"invalid coverage JSON at {coverage_path}:{exc.lineno}:{exc.colno}: {exc.msg}") from exc
    if not isinstance(payload, dict):
        raise BullseyeError("coverage JSON root must be an object")
    meta = payload.get("meta")
    files = payload.get("files")
    if not isinstance(meta, dict) or not isinstance(files, dict):
        raise BullseyeError("coverage JSON must contain object fields 'meta' and 'files'")
    branch_coverage = meta.get("branch_coverage")
    if branch_coverage is not True and not allow_line_only:
        raise BullseyeError(
            "coverage JSON does not contain branch coverage; regenerate with branch coverage or pass --allow-line-only"
        )

    warnings: list[str] = []
    if branch_coverage is not True:
        warnings.append("LINE_ONLY: branch evidence is unavailable; ranking is degraded")
    mapped: dict[str, CoverageFile] = {}
    for raw_path, raw_file in files.items():
        if not isinstance(raw_path, str):
            raise BullseyeError("coverage file keys must be strings")
        path = normalize_coverage_path(raw_path, repo, tracked_paths)
        if path is None:
            warnings.append(f"COVERAGE_SKIPPED: {raw_path} is not a tracked Python path in the target")
            continue
        if path in mapped:
            raise BullseyeError(f"multiple coverage entries map to the same tracked path: {path}")
        file_region = parse_coverage_region(raw_file, label=raw_path)
        raw_functions = raw_file.get("functions", {}) if isinstance(raw_file, dict) else {}
        functions: dict[str, CoverageRegion] = {}
        if raw_functions is not None:
            if not isinstance(raw_functions, dict):
                raise BullseyeError(f"coverage functions for {raw_path!r} must be an object")
            for name, raw_region in raw_functions.items():
                if not isinstance(name, str):
                    raise BullseyeError(f"coverage function names for {raw_path!r} must be strings")
                functions[name or "<module>"] = parse_coverage_region(raw_region, label=f"{raw_path}:{name or '<module>'}")
        mapped[path] = CoverageFile(path, file_region, functions)
    return mapped, meta, warnings


def derive_region(file_region: CoverageRegion, function: FunctionStatic) -> CoverageRegion:
    def in_region(line: int) -> bool:
        return function.start_line <= line <= function.end_line

    executed_lines = frozenset(line for line in file_region.executed_lines if in_region(line))
    missing_lines = frozenset(line for line in file_region.missing_lines if in_region(line))
    excluded_lines = frozenset(line for line in file_region.excluded_lines if in_region(line))
    executed_branches = tuple(pair for pair in file_region.executed_branches if in_region(pair[0]))
    missing_branches = tuple(pair for pair in file_region.missing_branches if in_region(pair[0]))
    return CoverageRegion(
        executed_lines,
        missing_lines,
        excluded_lines,
        executed_branches,
        missing_branches,
        len(executed_lines | missing_lines),
        len(executed_branches) + len(missing_branches),
    )


def percentile_map(values: dict[str, float]) -> dict[str, float]:
    if not values:
        return {}
    sorted_values = sorted(values.values())
    denominator = max(1, len(sorted_values) - 1)
    result: dict[str, float] = {}
    for key, value in values.items():
        left = bisect.bisect_left(sorted_values, value)
        right = bisect.bisect_right(sorted_values, value)
        midpoint = (left + right - 1) / 2
        result[key] = midpoint / denominator if len(sorted_values) > 1 else 1.0
    return result


def age_days(history: GitHistory, now_timestamp: int) -> int:
    if history.first_timestamp is None:
        return 0
    return max(0, int((now_timestamp - history.first_timestamp) / 86_400))


def calculate_history_percentiles(
    histories: dict[str, GitHistory], *, now_timestamp: int
) -> tuple[dict[str, float], dict[str, float], dict[str, int]]:
    ages = {path: math.log1p(age_days(item, now_timestamp)) for path, item in histories.items()}
    commits = {path: math.log1p(item.commit_count) for path, item in histories.items()}
    authors = {path: math.log1p(item.author_count) for path, item in histories.items()}
    lines = {path: math.log1p(item.lines_changed) for path, item in histories.items()}
    age_pct = percentile_map(ages)
    commit_pct = percentile_map(commits)
    author_pct = percentile_map(authors)
    line_pct = percentile_map(lines)
    churn_pct = {
        path: 0.45 * commit_pct[path] + 0.35 * line_pct[path] + 0.20 * author_pct[path]
        for path in histories
    }
    raw_age_days = {path: age_days(item, now_timestamp) for path, item in histories.items()}
    return age_pct, churn_pct, raw_age_days


def boundary_categories(function: FunctionStatic) -> dict[str, int]:
    counts: dict[str, int] = {}
    for boundary in function.boundaries:
        counts[boundary.category] = counts.get(boundary.category, 0) + 1
    return dict(sorted(counts.items()))


def static_surface(function: FunctionStatic) -> float:
    weighted = len(function.boundaries) + 0.75 * len(function.await_lines) + 1.25 * len(function.handlers)
    return 1.0 - math.exp(-weighted / 4.0) if weighted > 0 else 0.0


def handler_coverage(function: FunctionStatic, region: CoverageRegion) -> tuple[int, int]:
    fully_uncovered = 0
    partially_uncovered = 0
    for handler in function.handlers:
        lines = set(range(handler.start_line, handler.end_line + 1)) - set(region.excluded_lines)
        if not lines:
            continue
        executed = lines & set(region.executed_lines)
        missing = lines & set(region.missing_lines)
        if missing and not executed:
            fully_uncovered += 1
        elif missing:
            partially_uncovered += 1
    return fully_uncovered, partially_uncovered


def safe_ratio(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator > 0 else 0.0


def candidate_for(
    *,
    path: str,
    function: FunctionStatic,
    region: CoverageRegion,
    history: GitHistory,
    age_pct: float,
    churn_pct: float,
    raw_age_days: int,
) -> Candidate | None:
    uncovered_boundaries = sum(1 for boundary in function.boundaries if boundary.line in region.missing_lines)
    uncovered_awaits = sum(1 for line in function.await_lines if line in region.missing_lines)
    full_handlers, partial_handlers = handler_coverage(function, region)

    branch_gap = safe_ratio(len(region.missing_branches), region.num_branches)
    boundary_gap = safe_ratio(uncovered_boundaries, len(function.boundaries))
    handler_gap = safe_ratio(full_handlers + 0.5 * partial_handlers, len(function.handlers))
    statement_gap = safe_ratio(len(region.missing_lines), region.num_statements)

    has_error_gap = bool(
        region.missing_branches
        or uncovered_boundaries
        or uncovered_awaits
        or full_handlers
        or partial_handlers
    )
    if not has_error_gap:
        return None

    coverage_gap = min(
        1.0,
        0.40 * branch_gap
        + 0.30 * boundary_gap
        + 0.20 * handler_gap
        + 0.05 * statement_gap
        + 0.05 * safe_ratio(uncovered_awaits, len(function.await_lines)),
    )
    surface = static_surface(function)
    error_gap = coverage_gap * (0.75 + 0.25 * surface)
    epsilon = 0.05
    score = 100.0 * (
        max(age_pct, epsilon) ** 0.15
        * max(churn_pct, epsilon) ** 0.25
        * max(error_gap, epsilon) ** 0.45
        * max(surface, epsilon) ** 0.15
    )

    return Candidate(
        path=path,
        qualname=function.qualname,
        start_line=function.start_line,
        end_line=function.end_line,
        score=score,
        age_percentile=age_pct,
        churn_percentile=churn_pct,
        error_gap=error_gap,
        static_surface=surface,
        age_days=raw_age_days,
        commits=history.commit_count,
        authors=history.author_count,
        lines_changed=history.lines_changed,
        num_statements=region.num_statements,
        missing_lines=len(region.missing_lines),
        num_branches=region.num_branches,
        missing_branches=len(region.missing_branches),
        boundary_count=len(function.boundaries),
        uncovered_boundaries=uncovered_boundaries,
        await_count=len(function.await_lines),
        uncovered_awaits=uncovered_awaits,
        handler_count=len(function.handlers),
        fully_uncovered_handlers=full_handlers,
        partially_uncovered_handlers=partial_handlers,
        boundary_categories=boundary_categories(function),
    )


def unmeasured_for(
    *,
    path: str,
    function: FunctionStatic,
    history: GitHistory,
    age_pct: float,
    churn_pct: float,
    raw_age_days: int,
) -> UnmeasuredTarget | None:
    surface = static_surface(function)
    if surface <= 0:
        return None
    epsilon = 0.05
    hint = 100.0 * (
        max(age_pct, epsilon) ** 0.25
        * max(churn_pct, epsilon) ** 0.40
        * max(surface, epsilon) ** 0.35
    )
    return UnmeasuredTarget(
        path=path,
        qualname=function.qualname,
        start_line=function.start_line,
        end_line=function.end_line,
        history_surface_hint=hint,
        static_surface=surface,
        age_days=raw_age_days,
        commits=history.commit_count,
        authors=history.author_count,
        lines_changed=history.lines_changed,
        boundary_count=len(function.boundaries),
        await_count=len(function.await_lines),
        handler_count=len(function.handlers),
        boundary_categories=boundary_categories(function),
    )


def analyze(
    *,
    repo: Path,
    coverage_path: Path | None,
    include_tests: bool,
    exclude_globs: Sequence[str],
    allow_line_only: bool,
    allow_dirty: bool,
) -> dict[str, Any]:
    head = git_head(repo)
    dirty_paths = git_dirty_paths(repo)
    if dirty_paths and not allow_dirty:
        raise BullseyeError(
            "tracked files are dirty; run in a detached lab worktree or pass --allow-dirty explicitly:\n"
            + "\n".join(f"  {path}" for path in dirty_paths)
        )

    all_tracked = tracked_python_files(repo)
    included_paths = [
        path
        for path in all_tracked
        if should_include_path(path, include_tests=include_tests, exclude_globs=exclude_globs)
    ]
    if not included_paths:
        raise BullseyeError("no tracked Python files remain after path filtering")

    tracked_set = set(included_paths)
    histories = parse_git_history(repo, tracked_set)
    now_timestamp = int(dt.datetime.now(dt.timezone.utc).timestamp())
    age_pct, churn_pct, raw_ages = calculate_history_percentiles(histories, now_timestamp=now_timestamp)

    static_files = {path: parse_static_file(repo, path) for path in included_paths}

    coverage_files: dict[str, CoverageFile] = {}
    coverage_meta: dict[str, Any] | None = None
    warnings: list[str] = []
    if coverage_path is not None:
        coverage_files, coverage_meta, coverage_warnings = load_coverage(
            coverage_path,
            repo=repo,
            tracked_paths=tracked_set,
            allow_line_only=allow_line_only,
        )
        warnings.extend(coverage_warnings)
    else:
        warnings.append("NO_COVERAGE: targets are unmeasured and receive no attention score")

    candidates: list[Candidate] = []
    unmeasured: list[UnmeasuredTarget] = []
    for path, static in static_files.items():
        history = histories[path]
        coverage_file = coverage_files.get(path)
        if coverage_file is None:
            for function in static.functions:
                target = unmeasured_for(
                    path=path,
                    function=function,
                    history=history,
                    age_pct=age_pct[path],
                    churn_pct=churn_pct[path],
                    raw_age_days=raw_ages[path],
                )
                if target:
                    unmeasured.append(target)
            continue

        for function in static.functions:
            region = coverage_file.functions.get(function.qualname)
            if region is None:
                if function.qualname == "<module>" and not coverage_file.functions:
                    continue
                region = derive_region(coverage_file.file_region, function)
            candidate = candidate_for(
                path=path,
                function=function,
                region=region,
                history=history,
                age_pct=age_pct[path],
                churn_pct=churn_pct[path],
                raw_age_days=raw_ages[path],
            )
            if candidate:
                candidates.append(candidate)

    candidates.sort(key=lambda item: (-item.score, item.path, item.start_line, item.qualname))
    unmeasured.sort(
        key=lambda item: (-item.history_surface_hint, item.path, item.start_line, item.qualname)
    )

    warnings.append(
        "TRIAGE_ONLY: score ranks attention from current-path history, coverage gaps, and AST boundary heuristics; it is not defect probability or causal evidence"
    )
    if dirty_paths:
        warnings.append("DIRTY_TARGET: source was analyzed with tracked working-tree modifications")

    return {
        "schema_version": SCHEMA_VERSION,
        "tool": {"name": "bullseye", "version": VERSION},
        "target": {
            "repo": str(repo),
            "head": head,
            "dirty_paths": dirty_paths,
            "python_files_analyzed": len(included_paths),
            "history_scope": "current_path_on_HEAD_no_merges_no_rename_following",
        },
        "coverage": {
            "path": str(coverage_path) if coverage_path is not None else None,
            "meta": coverage_meta,
            "mapped_files": len(coverage_files),
            "unmeasured_files": len(set(included_paths) - set(coverage_files)),
        },
        "formula": {
            "score": "geometric(age_percentile^0.15, churn_percentile^0.25, error_gap^0.45, static_surface^0.15)",
            "error_gap": "syntactic coverage/provocation gap from missing branches, unexecuted fallible boundaries, awaits, and handlers",
            "note": "attention triage only",
        },
        "targets": [asdict(item) for item in candidates],
        "unmeasured_targets": [asdict(item) for item in unmeasured],
        "warnings": warnings,
    }


def compact_categories(categories: dict[str, int]) -> str:
    return ",".join(f"{name}:{count}" for name, count in categories.items()) or "none"


def render_text(report: dict[str, Any], *, limit: int) -> str:
    target = report["target"]
    coverage = report["coverage"]
    lines = [
        f"BULLSEYE {report['tool']['version']}",
        f"TARGET  {target['repo']} @ {target['head'][:12]}",
        f"INPUT   python={target['python_files_analyzed']} coverage={coverage['path'] or 'NONE'} mapped={coverage['mapped_files']} unmeasured_files={coverage['unmeasured_files']}",
        "RULE    attention triage only; score is not defect probability or causal evidence",
        "",
        "MEASURED ATTENTION TARGETS",
    ]
    targets = report["targets"][:limit]
    if not targets:
        lines.append("  none with measured coverage/provocation gaps")
    for index, item in enumerate(targets, start=1):
        location = f"{item['path']}::{item['qualname']}[{item['start_line']}-{item['end_line']}]"
        gap = (
            f"br={item['missing_branches']}/{item['num_branches']} "
            f"bnd={item['uncovered_boundaries']}/{item['boundary_count']} "
            f"await={item['uncovered_awaits']}/{item['await_count']} "
            f"handlers={item['fully_uncovered_handlers']}F+{item['partially_uncovered_handlers']}P/{item['handler_count']}"
        )
        history = (
            f"age={item['age_days']}d commits={item['commits']} authors={item['authors']} delta={item['lines_changed']}"
        )
        lines.append(f"{index:>3}. {item['score']:>5.1f}  {location}")
        lines.append(f"     GAP {gap}")
        lines.append(f"     SURFACE {compact_categories(item['boundary_categories'])}; {history}")

    unmeasured = report["unmeasured_targets"][:limit]
    lines.extend(["", "UNMEASURED STATIC/HISTORY SURFACES"])
    if not unmeasured:
        lines.append("  none")
    for index, item in enumerate(unmeasured, start=1):
        location = f"{item['path']}::{item['qualname']}[{item['start_line']}-{item['end_line']}]"
        lines.append(
            f"{index:>3}. hint={item['history_surface_hint']:>5.1f}  {location}  "
            f"surface={compact_categories(item['boundary_categories'])} await={item['await_count']} handlers={item['handler_count']} "
            f"age={item['age_days']}d commits={item['commits']} delta={item['lines_changed']}"
        )

    lines.extend(["", "WARNINGS"])
    lines.extend(f"- {warning}" for warning in report["warnings"])
    return "\n".join(lines) + "\n"


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="bullseye",
        description="Rank Python attention targets using Git history, coverage.py JSON, and AST boundary heuristics.",
    )
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="Git repository to analyze (default: cwd)")
    parser.add_argument(
        "--coverage",
        type=Path,
        default=Path("coverage.json"),
        help="coverage.py JSON report (default: coverage.json relative to repo)",
    )
    parser.add_argument(
        "--allow-missing-coverage",
        action="store_true",
        help="emit unmeasured history/static surfaces when the coverage JSON is absent",
    )
    parser.add_argument(
        "--allow-line-only",
        action="store_true",
        help="accept coverage without branch data and label the degraded result",
    )
    parser.add_argument(
        "--allow-dirty",
        action="store_true",
        help="analyze tracked working-tree modifications instead of requiring a frozen target",
    )
    parser.add_argument("--include-tests", action="store_true", help="include test paths in the target set")
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="GLOB",
        help="exclude a repository-relative path glob; repeatable",
    )
    parser.add_argument("--limit", type=int, default=25, help="maximum targets per text section (default: 25)")
    parser.add_argument("--format", choices=("text", "json"), default="text", help="output format")
    parser.add_argument("--output", type=Path, help="write output to this path instead of stdout")
    parser.add_argument("--version", action="version", version=f"bullseye {VERSION}")
    args = parser.parse_args(argv)
    if args.limit < 1:
        parser.error("--limit must be at least 1")
    return args


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    repo = resolve_repo(args.repo)
    coverage_path: Path | None
    requested_coverage = args.coverage
    if not requested_coverage.is_absolute():
        requested_coverage = repo / requested_coverage
    requested_coverage = requested_coverage.resolve()
    if requested_coverage.exists():
        coverage_path = requested_coverage
    elif args.allow_missing_coverage:
        coverage_path = None
    else:
        raise BullseyeError(
            f"coverage JSON does not exist: {requested_coverage}; generate branch coverage or pass --allow-missing-coverage"
        )

    report = analyze(
        repo=repo,
        coverage_path=coverage_path,
        include_tests=args.include_tests,
        exclude_globs=args.exclude,
        allow_line_only=args.allow_line_only,
        allow_dirty=args.allow_dirty,
    )
    if args.format == "json":
        rendered = json.dumps(report, indent=2, sort_keys=True) + "\n"
    else:
        rendered = render_text(report, limit=args.limit)

    if args.output:
        output_path = args.output.expanduser().resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BullseyeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
