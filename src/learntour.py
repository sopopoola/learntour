#!/usr/bin/env python3
"""LearnTour: learning-aware code tours that co-evolve with the code.

LearnTour extends CodeTour tour files with learning metadata and
checks them against the code, so a tour that no longer matches the code fails
the build the way a broken test does. Tours are read from .learn/tours/ (a
conventional home for a repository's learning material) or, if that does not exist, from
CodeTour's .tours/, so existing tours can be upgraded in place. Tours stay valid CodeTour files: the
extension only adds fields, so CodeTour can still play them.

Tour-level metadata ("learning"):
  id             stable identifier used by prerequisites (default: file name)
  objectives     what the learner should be able to do afterwards
  prerequisites  ids of tours to take first
  level          beginner | intermediate | advanced

Step-level metadata:
  anchor         {"symbol": "Router.dispatch"}: the code element the step explains;
                 survives line moves, unlike CodeTour's "line"
  checkpoint     question (string, or {"question": ..., "answer": ...}) to test understanding
  fade           learners who have passed this many checkpoints see a prompt instead of
                 the explanation (scaffolding that fades as competence grows)
  reviewed       commit at which a maintainer last confirmed the step matches the code
  fingerprint    hash of the anchored code at that commit, used when the commit no longer
                 exists (for example, after a squash merge)

Commands:
  init       set up a repository: tour folder, CI workflow, and VS Code setting
  new        create a tour with its learning block
  add        append a step, anchored to a symbol and marked as reviewed
  validate   check tour structure, prerequisites, and reviewed commits
  check      compare every step with the code; for CI (exit 1 on broken steps)
  suggest-anchors  propose anchors for steps that have only a line number
  sync       update CodeTour "line" fields from anchors
  review     mark steps as reviewed at a commit, after updating their explanations
  render     write plain CodeTour files adapted to a learner (fading, prerequisite order)
  replay     replay the check over a range of commits (evaluation)

Symbols are resolved with Python's ast for Python, and with lightweight declaration
patterns plus brace matching for JavaScript/TypeScript, Java, Go, and Rust.
Requires Python 3.9+ and git; no other dependencies.
"""
import argparse
import ast
import csv
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

VERSION = "0.1.0"
LEVELS = ("beginner", "intermediate", "advanced")
LANG_BY_EXT = {".py": "python", ".js": "js", ".jsx": "js", ".mjs": "js", ".cjs": "js", ".ts": "js",
               ".tsx": "js", ".java": "java", ".go": "go", ".rs": "rust"}
SEVERITY = {"ok": 0, "drift": 1, "unanchored": 2, "unreviewed": 2, "stale": 3, "broken": 4}
CODETOUR_DIRS = (".tours", ".vscode/tours", ".github/tours")  # where the CodeTour extension looks for tours
CI_WORKFLOW = """\
# Check code tours on every pull request, like tests.
# Broken steps (missing file or symbol) fail the build; changed steps appear as
# warnings on the pull request. Add --strict to 'check' to fail on those too.
name: learntour
on: [pull_request]
permissions:
  contents: read
jobs:
  tours:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0   # the 'reviewed' commits must be available
      - uses: actions/setup-python@v7
        with:
          python-version: "3.12"
      - run: pip install "learntour==@VERSION@.*"
      - run: learntour@OPTIONS@ validate
      - run: learntour@OPTIONS@ check --format github
"""
FADE_PROMPT = ("*Before reading on, explain to yourself what this code does and why. "
               "You have passed enough checkpoints to try this one unaided.*")


# ==========================================================================
# git helpers
# ==========================================================================
class Git:
    def __init__(self, root):
        self.root = Path(root)
        self._shown = {}  # (commit, path) -> content; commits are immutable, so this is safe to cache
        self._prefix = None

    def run(self, *args, check=True):
        result = subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True,
                                encoding="utf-8", errors="replace")
        if check and result.returncode:
            raise RuntimeError(f"git {' '.join(args)}: {result.stderr.strip()}")
        return result

    def rev(self, rev="HEAD", short=False):
        out = self.run("rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}", check=False).stdout.strip()
        return (out[:12] if short else out) or None

    @property
    def prefix(self):
        """Path of `root` inside the git repository, e.g. 'packages/api/'; '' at the top level."""
        if self._prefix is None:
            self._prefix = self.run("rev-parse", "--show-prefix", check=False).stdout.strip()
        return self._prefix

    def show(self, rev, path):
        key = (rev, path)
        if key in self._shown:
            return self._shown[key]
        result = self.run("show", f"{rev}:{self.prefix}{path}", check=False)
        content = result.stdout if result.returncode == 0 else None
        if re.fullmatch(r"[0-9a-f]{7,40}", rev):  # cache only immutable commit ids, not HEAD or branches
            self._shown[key] = content
        return content

    def renamed_to(self, rev, path, head="HEAD"):
        out = self.run("diff", "-M", "--name-status", rev, head, check=False).stdout
        for line in out.splitlines():
            parts = line.split("\t")
            if parts[0].startswith("R") and len(parts) == 3 and parts[1] == self.prefix + path:
                return parts[2][len(self.prefix):] if parts[2].startswith(self.prefix) else "/" + parts[2]
        return None

    def commits(self, start, end):
        out = self.run("rev-list", "--reverse", "--first-parent", f"{start}..{end}").stdout
        return out.split()

    def subject(self, rev):
        return self.run("log", "-1", "--format=%cs %s", rev).stdout.strip()


def find_root(start="."):
    """The top level of the git repository that contains `start`, or `start` itself outside git."""
    top = Git(start).run("rev-parse", "--show-toplevel", check=False).stdout.strip()
    return top or str(start)


class Reader:
    """Reads files from the working tree (rev=None) or from a commit."""

    def __init__(self, git, rev=None):
        self.git, self.rev = git, rev

    def read(self, path):
        if self.rev is None:
            p = self.git.root / path
            return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else None
        return self.git.show(self.rev, path)


# ==========================================================================
# Symbol resolution
# ==========================================================================
def resolve(source, symbol, path):
    """Return (start_line, end_line), 1-based inclusive, of `symbol` in `source`, or None."""
    lang = LANG_BY_EXT.get(Path(path).suffix.lower())
    if lang == "python":
        return resolve_python(source, symbol)
    if lang:
        return resolve_braced(source, symbol, lang)
    return None


def resolve_python(source, symbol):
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    nodes, found = tree.body, None
    for part in symbol.split("."):
        found = None
        for n in nodes:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == part:
                found = n
            elif isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == part for t in n.targets):
                found = n
            elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.target.id == part:
                found = n
            if found:
                break
        if found is None:
            return None
        nodes = getattr(found, "body", [])
    start = min([d.lineno for d in getattr(found, "decorator_list", [])] + [found.lineno])
    return start, found.end_lineno


def _patterns(lang, name, kind):
    """Declaration patterns for `name`, or for any name if it is None, in order of preference.

    `kind` is 'container', 'type first', or 'any'."""
    n = r"(?P<name>[\w$]+)" if name is None else re.escape(name)
    pub = r"(?:pub(?:\([^)]*\))?\s+)?"
    containers = {
        "js": [rf"^[ \t]*(?:export\s+)?(?:default\s+)?(?:abstract\s+)?(?:class|interface|enum|namespace)\s+{n}\b"],
        "java": [rf"^[ \t]*(?:@[\w.]+(?:\([^)\n]*\))?[ \t]+)*"
                 rf"(?:(?:public|private|protected|static|final|abstract|sealed|non-sealed|strictfp)\s+)*"
                 rf"(?:class|interface|enum|record|@interface)\s+{n}\b"],
        "go": [rf"^type\s+{n}\b"],
        "rust": [rf"^[ \t]*{pub}(?:struct|enum|trait|mod|union)\s+{n}\b",
                 rf"^[ \t]*impl(?:<[^>{{]*>)?\s+(?:[\w:]+(?:<[^>{{]*>)?\s+for\s+)?{n}\b"],
    }[lang]
    members = {
        "js": [rf"^[ \t]*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*{n}\s*[(<]",
               rf"^[ \t]*(?:export\s+)?(?:const|let|var)\s+{n}\s*[:=]",
               rf"^[ \t]*(?:(?:public|private|protected|static|async|get|set|readonly|override|abstract)\s+)*"
               rf"\*?{n}\s*(?:<[^>]*>)?\s*\((?=.*\)\s*(?::[^={{;]+)?\{{)"],
        "java": [rf"^[ \t]*(?:@\w+(?:\([^)]*\))?\s+)*(?:(?:public|private|protected|static|final|abstract|"
                 rf"synchronized|native|default)\s+)*(?:<[^>]+>\s+)?(?!return\b|new\b|throw\b|else\b|case\b)"
                 rf"(?:[\w.$]+(?:<[^;{{}}]*>)?(?:\[\])*\s+)?{n}\s*\("],
        "go": [rf"^func\s+{n}\s*[(\[]", rf"^(?:var|const)\s+{n}\b"],
        "rust": [rf"^[ \t]*{pub}(?:default\s+)?(?:const\s+|async\s+|unsafe\s+|extern\s+\"[^\"]*\"\s+)*fn\s+{n}\b",
                 rf"^[ \t]*{pub}(?:const|static)\s+{n}\b"],
    }[lang]
    if kind == "container":
        return containers
    return containers + members if kind == "type first" else members + containers


def _skip_literal(src, i, lang):
    """If a string or comment starts at i, return the index just past it; else None."""
    two = src[i:i + 2]
    if two == "//":
        j = src.find("\n", i)
        return len(src) if j < 0 else j
    if two == "/*":
        j = src.find("*/", i + 2)
        return len(src) if j < 0 else j + 2
    c = src[i]
    quotes = {"js": "\"'`", "java": "\"'", "go": "\"'`", "rust": "\""}[lang]
    if lang == "rust" and c == "'":  # char literal, not a lifetime
        m = re.match(r"'(?:\\.|[^\\'])'", src[i:i + 12])
        return i + m.end() if m else None
    if c in quotes:
        j = i + 1
        while j < len(src):
            if src[j] == "\\" and c != "`":
                j += 2
                continue
            if src[j] == c:
                return j + 1
            if src[j] == "\n" and c in "\"'":
                return j
            j += 1
        return len(src)
    return None


def _block_end(src, pos, lang):
    """From the end of a declaration match, return the offset where its body ends."""
    i, parens, line_start = pos, 0, pos
    while i < len(src):
        skip = _skip_literal(src, i, lang)
        if skip is not None:
            i = skip
            continue
        c = src[i]
        if c in "([":
            parens += 1
        elif c in ")]":
            parens -= 1
        elif c == "{" and parens <= 0:
            depth = 0
            while i < len(src):
                skip = _skip_literal(src, i, lang)
                if skip is not None:
                    i = skip
                    continue
                if src[i] == "{":
                    depth += 1
                elif src[i] == "}":
                    depth -= 1
                    if depth == 0:
                        return i + 1
                i += 1
            return len(src)
        elif c == ";" and parens <= 0:
            return i + 1
        elif c == "\n" and parens <= 0:
            so_far = src[line_start:i].rstrip()
            following = src[i + 1:].lstrip()
            if not so_far.endswith(("=", "=>", "(", ",", "{", "[", "->")) and not following.startswith("{"):
                return i
        i += 1
    return len(src)


def _is_declaration(src, m, lang):
    """Reject Java matches that are really calls, e.g. a statement 'foo(x);'."""
    text = m.group(0)
    if lang != "java" or not text.rstrip().endswith("("):
        return True
    depth, j = 1, m.end()
    while j < len(src) and depth:
        depth += {"(": 1, ")": -1}.get(src[j], 0)
        j += 1
    rest = src[j:j + 300]
    throws = r"\s*(?:throws\s+[\w.,\s<>]+?)?"
    if re.match(throws + r"\s*\{", rest):
        return True
    has_type = re.search(r"[\w>\]]\s+[\w$]+\s*\($", text) is not None
    return has_type and re.match(throws + r"\s*;", rest) is not None


def resolve_braced(source, symbol, lang):
    parts = symbol.split(".")

    def find(parts, lo, hi, enclosing=None):
        part, rest = parts[0], parts[1:]
        # A Java constructor has its class's name: Router is the class, and Router.Router its constructor.
        kind = "container" if rest else "type first" if lang == "java" and part != enclosing else "any"
        if lang == "go" and len(parts) == 2:  # Go methods live outside the type: func (r *T) m(
            pat = rf"^func\s*\(\s*\w*\s*\*?\s*{re.escape(part)}(?:\[[^\]]*\])?\s*\)\s*{re.escape(rest[0])}\s*[(\[]"
            m = re.compile(pat, re.M).search(source, lo, hi)
            if m:
                return m.start(), _block_end(source, m.end(), lang)
        for pat in _patterns(lang, part, kind):
            for m in re.compile(pat, re.M).finditer(source, lo, hi):
                if not _is_declaration(source, m, lang):
                    continue
                start, end = m.start(), _block_end(source, m.end(), lang)
                if not rest:
                    return start, end
                inner = find(rest, start, end, part)
                if inner:
                    return inner
        return None

    span = find(parts, 0, len(source))
    if not span:
        return None
    start, end = span
    first = source.count("\n", 0, start) + 1
    last = source.count("\n", 0, max(start, end - 1)) + 1
    return first, last


# Words that the patterns take for a name when they look for any name, as in 'const fn f' or 'if (x) {'.
NOT_NAMES = {"if", "for", "while", "switch", "catch", "return", "synchronized", "function", "extends", "implements",
             "fn", "mut", "async", "unsafe", "extern"}


def declarations_python(source):
    """Yield (symbol, first line, last line, is a class) for every declaration; raises SyntaxError."""
    def visit(node, prefix, in_function):
        for n in ast.iter_child_nodes(node):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                is_class = isinstance(n, ast.ClassDef)
                yield (prefix + n.name, min([d.lineno for d in n.decorator_list] + [n.lineno]), n.end_lineno, is_class)
                yield from visit(n, f"{prefix}{n.name}.", not is_class)
            elif isinstance(n, (ast.Assign, ast.AnnAssign)):
                targets = n.targets if isinstance(n, ast.Assign) else [n.target]
                names = [t.id for t in targets if isinstance(t, ast.Name)]
                if names and not in_function:  # local variables are not worth an anchor
                    yield prefix + names[0], n.lineno, n.end_lineno, False
            else:
                yield from visit(n, prefix, in_function)
    return visit(ast.parse(source), "", False)


def _line_starts(source, lang):
    """For each line, the brace depth where it starts, or None if it starts inside a string or comment."""
    starts, depth, i = [0], 0, 0
    while i < len(source):
        end = _skip_literal(source, i, lang)
        if end is not None and end > i:
            starts += [None] * source.count("\n", i, end)
            i = end
            continue
        if source[i] == "\n":
            starts.append(depth)
        else:
            depth += {"{": 1, "}": -1}.get(source[i], 0)
        i += 1
    return starts


def declarations_braced(source, lang, depths):
    """Yield (symbol, first line, last line, is a container) for the declarations that a tour can name."""
    found = {}  # first line -> (name, last line, is a container, is a JS function, is a JS method)
    patterns = [(p, True) for p in _patterns(lang, None, "container")]
    patterns += [(p, False) for p in _patterns(lang, None, "any") if (p, True) not in patterns]
    if lang == "go":
        patterns.append((r"^func\s*\(\s*\w*\s*\*?\s*(?P<type>\w+)(?:\[[^\]]*\])?\s*\)\s*(?P<name>\w+)\s*[(\[]", False))
    for pattern, container in patterns:
        for m in re.compile(pattern, re.M).finditer(source):
            first = source.count("\n", 0, m.start()) + 1
            if first in found or m["name"] in NOT_NAMES or depths[first - 1] is None \
                    or not _is_declaration(source, m, lang):
                continue
            end = _block_end(source, m.end(), lang)
            name = f"{m['type']}.{m['name']}" if "type" in m.groupdict() else m["name"]
            is_function = re.search(r"\bfunction\b", m.group(0)) is not None
            is_method = lang == "js" and not container and not is_function \
                and not re.search(r"\b(?:const|let|var)\s", m.group(0))
            found[first] = (name, source.count("\n", 0, max(m.start(), end - 1)) + 1, container, is_function, is_method)
    parents = []  # declarations around the current one: (symbol, last line, is a container, depth)
    for first, (name, last, container, is_function, is_method) in sorted(found.items()):
        while parents and parents[-1][1] < first:
            parents.pop()
        parent, _, in_container, depth = parents[-1] if parents else ("", 0, True, -1)
        if not in_container or is_method and not parent:
            continue  # local to a function, or a call such as 'describe("x", function () {'
        if depths[first - 1] != depth + 1 and not is_function:
            continue
        symbol = f"{parent}.{name}" if parent else name
        yield symbol, first, last, container
        parents.append((symbol, last, container, depths[first - 1]))


def enclosing_symbol(source, line, path):
    """The innermost symbol around `line`, as (symbol, None), or (None, why there is none).

    A symbol is returned only if resolve() finds the same declaration again."""
    lang, lines, depths = LANG_BY_EXT.get(Path(path).suffix.lower()), source.splitlines(), []
    if not lang:
        return None, f"symbols cannot be found in {Path(path).suffix or 'such'} files"
    if not 1 <= line <= len(lines):
        return None, f"line {line} is past the end of {path}"
    if lang == "python":
        try:
            found = list(declarations_python(source))
        except (SyntaxError, ValueError):
            return None, f"{path} cannot be parsed"
    else:
        depths = _line_starts(source, lang)
        found = list(declarations_braced(source, lang, depths))
    # A comment or annotation belongs to the declaration right below it.
    below, first_lines = line, {first for _, first, _, _ in found}
    marks = ("#", "@") if lang == "python" else ("//", "/*", "*", "@", "#[")
    while below <= len(lines) and below not in first_lines and lines[below - 1].strip().startswith(marks):
        below += 1
    line = below if below in first_lines else line
    around = [d for d in found if d[1] <= line <= d[2]]
    if not around:
        return None, "not inside a named symbol"
    symbol, first, last, container = max(around, key=lambda d: d[1])
    if depths and container and line > first and (depths[line - 1] or 0) > depths[first - 1] + 1:
        return None, f"inside {symbol}, in code that has no name or a declaration LearnTour does not recognize"
    span = resolve(source, symbol, path)
    if not span:
        return None, f"{symbol} is declared where an anchor cannot find it"
    if span[0] != first:
        return None, f"{symbol} is declared more than once, and an anchor would match line {span[0]}"
    return symbol, None


def _normalized(source, span):
    lines = source.splitlines()[span[0] - 1:span[1]]
    return [re.sub(r"\s+", " ", l.strip()) for l in lines if l.strip()]


def change_size(old, old_span, new, new_span):
    """Lines added and removed between two versions of a region, ignoring whitespace."""
    a, b = _normalized(old, old_span), _normalized(new, new_span)
    added = removed = 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if tag != "equal":
            removed += i2 - i1
            added += j2 - j1
    return added, removed


def fingerprint(source, span):
    """Hash of a code region that ignores whitespace-only changes (indentation, spacing, blank lines)."""
    norm = "\n".join(_normalized(source, span))
    return hashlib.sha1(norm.encode()).hexdigest()


def mark_reviewed(step, git, rev):
    """Record that `step` matches the code at commit `rev`."""
    step["reviewed"] = rev
    step.pop("fingerprint", None)
    symbol = (step.get("anchor") or {}).get("symbol")
    source = git.show(rev, step["file"]) if symbol else None
    span = resolve(source, symbol, step["file"]) if source is not None else None
    if span:
        step["fingerprint"] = fingerprint(source, span)


# ==========================================================================
# Tours
# ==========================================================================
def load_tours(tour_dir):
    tours = []
    for path in sorted(Path(tour_dir).glob("*.tour")):
        data = json.loads(path.read_text(encoding="utf-8"))
        learning = data.get("learning", {})
        tours.append({"path": path, "data": data, "id": learning.get("id", path.stem)})
    return tours


def save_tour(tour):
    tour["path"].write_text(json.dumps(tour["data"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def find_tour(tours, name):
    """The tour with this id or file name (with or without .tour), or None."""
    return next((t for t in tours if name in (t["id"], t["path"].name, t["path"].stem)), None)


def ordered(tours):
    """Tours in prerequisite order (stable by file name); raises on cycles."""
    by_id = {t["id"]: t for t in tours}
    done, visiting, out = set(), set(), []

    def visit(t):
        if t["id"] in done:
            return
        if t["id"] in visiting:
            raise ValueError(f"prerequisite cycle through '{t['id']}'")
        visiting.add(t["id"])
        for pre in t["data"].get("learning", {}).get("prerequisites", []):
            if pre in by_id:
                visit(by_id[pre])
        visiting.discard(t["id"])
        done.add(t["id"])
        out.append(t)

    for t in tours:
        visit(t)
    return out


def checkpoint_text(cp):
    return cp.get("question", "") if isinstance(cp, dict) else str(cp)


# ==========================================================================
# validate
# ==========================================================================
def validate(tours, git):
    problems = []
    ids = [t["id"] for t in tours]
    for dup in {i for i in ids if ids.count(i) > 1}:
        problems.append(("error", f"duplicate tour id '{dup}'"))
    for t in tours:
        where, d = t["path"].name, t["data"]
        learning = d.get("learning", {})
        if not d.get("title"):
            problems.append(("error", f"{where}: missing title"))
        if not isinstance(d.get("steps"), list) or not d["steps"]:
            problems.append(("error", f"{where}: no steps; add one with 'learntour add'"))
        if learning.get("level") and learning["level"] not in LEVELS:
            problems.append(("error", f"{where}: level must be one of {', '.join(LEVELS)}"))
        if not learning.get("objectives"):
            problems.append(("warning", f"{where}: no learning objectives"))
        for pre in learning.get("prerequisites", []):
            if pre not in ids:
                problems.append(("error", f"{where}: unknown prerequisite '{pre}'"))
        for i, s in enumerate(d.get("steps", []), start=1):
            if "fade" in s and (not isinstance(s["fade"], int) or s["fade"] < 1):
                problems.append(("error", f"{where} step {i}: fade must be an integer of at least 1"))
            if "anchor" in s and not isinstance(s["anchor"].get("symbol"), str):
                problems.append(("error", f"{where} step {i}: anchor needs a 'symbol' string"))
            if "anchor" in s and "file" not in s:
                problems.append(("error", f"{where} step {i}: anchor without a file"))
            if s.get("reviewed") and not git.rev(s["reviewed"]):
                if not s.get("anchor"):  # nothing is compared with this commit
                    problems.append(("warning", f"{where} step {i}: reviewed commit {s['reviewed']} not found"))
                elif not s.get("fingerprint"):
                    problems.append(("error", f"{where} step {i}: reviewed commit {s['reviewed']} not found; "
                                              f"check out full history in CI, or review the step again"))
    try:
        ordered(tours)
    except ValueError as exc:
        problems.append(("error", str(exc)))
    return problems


# ==========================================================================
# check
# ==========================================================================
def check_step(step, reader, git):
    """Return (status, message, resolved_span)."""
    path = step.get("file")
    if not path:
        return "ok", "content-only step", None
    current = reader.read(path)
    reviewed = step.get("reviewed")
    if current is None:
        moved = git.renamed_to(reviewed, path, reader.rev or "HEAD") if reviewed else None
        hint = f"; renamed to {moved}?" if moved else ""
        return "broken", f"file {path} not found{hint}", None
    anchor = (step.get("anchor") or {}).get("symbol")
    if not anchor:
        line = step.get("line")
        if line and line > len(current.splitlines()):
            return "broken", f"line {line} is past the end of {path}", None
        return "unanchored", "step is tied to a line number, not a symbol; add an anchor", None
    span = resolve(current, anchor, path)
    if span is None:
        return "broken", f"symbol {anchor} not found in {path}", None
    if not reviewed:
        return "unreviewed", f"{anchor} has never been reviewed; run 'learntour review'", span
    base = git.show(reviewed, path)
    base_span = resolve(base, anchor, path) if base is not None else None
    if base is None and step.get("fingerprint") and not git.rev(reviewed):
        # The commit was squashed, rebased, or not fetched: compare with the recorded hash instead.
        if step["fingerprint"] != fingerprint(current, span):
            return "stale", f"{anchor} changed since it was reviewed; update the explanation if needed, " \
                            f"then re-review", span
    elif base_span is None:
        return "unreviewed", f"{anchor} cannot be found at reviewed commit {reviewed}; re-review", span
    elif fingerprint(base, base_span) != fingerprint(current, span):
        added, removed = change_size(base, base_span, current, span)
        return ("stale", f"{anchor} changed since {reviewed} (+{added}/-{removed} lines); "
                         f"update the explanation if needed, then re-review", span)
    if step.get("line") and step["line"] != span[0]:
        return "drift", f"line {step['line']} should be {span[0]}; run 'learntour sync'", span
    return "ok", "", span


def check_tours(tours, reader, git):
    results = []
    for t in tours:
        for i, step in enumerate(t["data"].get("steps", []), start=1):
            status, message, span = check_step(step, reader, git)
            results.append({"tour": t["path"].name, "tour_id": t["id"], "step": i, "file": step.get("file", ""),
                            "symbol": (step.get("anchor") or {}).get("symbol", ""), "status": status,
                            "message": message, "line": span[0] if span else step.get("line")})
    return results


def annotation(level, message, **properties):
    """A GitHub workflow command; see 'Workflow commands for GitHub Actions' for the escaping rules."""
    def escape(text, extra=""):
        for c in "%\r\n" + extra:  # '%' first, because the escapes contain it
            text = text.replace(c, f"%{ord(c):02X}")
        return text
    props = ",".join(f"{k}={escape(str(v), ':,')}" for k, v in properties.items())
    return f"::{level} {props}::{escape(message)}"


def report(results, fmt, tour_dir, prefix=""):
    if fmt == "json":
        print(json.dumps(results, indent=2))
        return
    if fmt == "github":  # annotations shown on the pull request, and nothing else
        for r in results:
            level = {"broken": "error", "stale": "warning", "unreviewed": "warning",
                     "unanchored": "warning", "drift": "notice"}.get(r["status"])
            if level:
                target = {"file": prefix + r["file"], "line": r["line"]} if r["file"] and r["line"] else \
                    {"file": f"{prefix}{tour_dir}/{r['tour']}"}
                print(annotation(level, f"{r['tour']} step {r['step']}: {r['message']}", **target,
                                 title=f"LearnTour {r['status']}"))
        return
    for r in results:
        if r["status"] != "ok" or fmt == "text-all":
            print(f"{r['status']:<10} {r['tour']} step {r['step']:<3} {r['message']}")
    counts = {s: sum(r["status"] == s for r in results) for s in SEVERITY}
    print("summary: " + ", ".join(f"{n} {s}" for s, n in counts.items() if n) + f" ({len(results)} steps)")


# ==========================================================================
# render (fading and prerequisite order)
# ==========================================================================
def render(tours, passed, reader, out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    seq = ordered(tours)
    for k, t in enumerate(seq):
        d = json.loads(json.dumps(t["data"]))
        learning = d.pop("learning", {})
        header = []
        if learning.get("objectives"):
            header.append("**After this tour you should be able to:** " + "; ".join(learning["objectives"]))
        if learning.get("prerequisites"):
            header.append("**Take first:** " + ", ".join(learning["prerequisites"]))
        if header:
            d["description"] = "\n\n".join(header + ([d["description"]] if d.get("description") else []))
        for step in d.get("steps", []):
            anchor = (step.pop("anchor", None) or {}).get("symbol")
            fade, cp = step.pop("fade", None), step.pop("checkpoint", None)
            step.pop("reviewed", None)
            step.pop("fingerprint", None)
            if anchor and step.get("file"):
                source = reader.read(step["file"])
                span = resolve(source, anchor, step["file"]) if source else None
                if span:
                    step["line"] = span[0]
            parts = [FADE_PROMPT] if fade is not None and passed >= fade else [step.get("description", "")]
            if cp:
                parts.append(f"**Checkpoint:** {checkpoint_text(cp)}")
            step["description"] = "\n\n".join(p for p in parts if p)
        d["isPrimary"] = k == 0
        if k + 1 < len(seq):
            d["nextTour"] = seq[k + 1]["data"]["title"]
        (out_dir / t["path"].name).write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return [t["path"].name for t in seq]


# ==========================================================================
# replay (evaluation over history)
# ==========================================================================
def replay(tours, git, start, end, every, out_csv):
    commits = git.commits(start, end)[::max(1, every)]
    previous, rows, first_flag = {}, [], {}
    for n, rev in enumerate(commits, start=1):
        reader = Reader(git, rev)
        for r in check_tours(tours, reader, git):
            key = (r["tour"], r["step"])
            if previous.get(key) != r["status"]:  # record only changes of status
                rows.append({"commit": rev[:12], "commit_index": n, "commit_info": git.subject(rev),
                             **{k: r[k] for k in ("tour", "step", "symbol", "status", "message")}})
                previous[key] = r["status"]
            if r["status"] in ("stale", "broken") and key not in first_flag:
                first_flag[key] = (n, r["status"])
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["commit", "commit_index", "commit_info", "tour", "step", "symbol",
                                               "status", "message"])
        writer.writeheader()
        writer.writerows(rows)
    steps = sum(len(t["data"].get("steps", [])) for t in tours)
    return {"commits_replayed": len(commits), "steps": steps,
            "steps_flagged": len(first_flag),
            "flagged_stale_first": sum(s == "stale" for _, s in first_flag.values()),
            "flagged_broken_first": sum(s == "broken" for _, s in first_flag.values()),
            "final_status": {s: sum(v == s for v in previous.values()) for s in SEVERITY if s in previous.values()},
            "first_flag_commit_index": {f"{k[0]}#{k[1]}": v[0] for k, v in sorted(first_flag.items())}}


# ==========================================================================
# Creating tours
# ==========================================================================
class UserError(Exception):
    """A problem the user can fix; the command stops before writing anything."""


def interactive():
    return sys.stdin.isatty()


def ask(prompt):
    try:
        return input(prompt).strip()
    except EOFError:  # Ctrl-D: same as leaving the answer blank
        print()
        return ""


def ask_objectives():
    print("After this tour, the learner can ... (one per line, blank line to finish)")
    return list(iter(lambda: ask("  objective: "), ""))


def slug(title):
    return re.sub(r"[\W_]+", "-", title.lower()).strip("-")


def new_tour(tours, tour_dir, title, tour_id=None, objectives=None, level=None, prerequisites=None):
    """Create a tour without steps and save it. Asks for what is missing when run in a terminal."""
    title = title.strip()
    if not title:
        raise UserError("the title is empty")
    tour_id = slug(title) if tour_id is None else tour_id
    if not re.fullmatch(r"\w[\w.-]*", tour_id):  # the id is also the file name
        raise UserError(f"'{tour_id}' cannot be a tour id; choose one with --id "
                        f"(letters, digits, '-', '_' and '.')")
    path = Path(tour_dir) / f"{tour_id}.tour"
    if find_tour(tours, tour_id) or path.exists():
        raise UserError(f"a tour '{tour_id}' already exists; choose another id with --id")
    known = [t["id"] for t in tours]

    def unknown(ids):
        return [i for i in ids if i not in known]

    if unknown(prerequisites or []):
        raise UserError(f"unknown prerequisite '{unknown(prerequisites)[0]}'; "
                        f"existing tours: {', '.join(known) or 'none'}")
    if interactive():
        objectives = objectives or ask_objectives()
        while level is None:
            answer = ask(f"Level ({', '.join(LEVELS)}; blank to skip): ").lower()
            if answer in LEVELS or not answer:
                level = answer
        while prerequisites is None and known:
            ids = re.split(r"[,\s]+", ask(f"Tours to take first, from {', '.join(known)} (blank for none): "))
            ids = [i for i in ids if i]
            if unknown(ids):
                print(f"  no tour '{unknown(ids)[0]}'")
            else:
                prerequisites = ids
    learning = {"id": tour_id, "objectives": objectives, "prerequisites": prerequisites, "level": level}
    tour = {"path": path, "id": tour_id,
            "data": {"$schema": "https://aka.ms/codetour-schema", "title": title,
                     "learning": {k: v for k, v in learning.items() if v}, "steps": []}}
    path.parent.mkdir(parents=True, exist_ok=True)
    save_tour(tour)
    return tour


def repo_path(root, file):
    """`file`, given relative to the current folder or to the repository, as a path from the repository root."""
    root = os.path.realpath(root)
    for base in (os.getcwd(), root):
        for path in (os.path.normpath(os.path.join(base, file)), os.path.realpath(os.path.join(base, file))):
            if os.path.isfile(path) and path.startswith(os.path.join(root, "")):
                return Path(os.path.relpath(path, root)).as_posix()
    raise UserError(f"no file {file} in {root}")


def why_not_reviewed(step, git):
    """Why a new step cannot be marked as reviewed at HEAD, or None if it can."""
    if not git.rev():
        return "there is no commit yet"
    path, symbol = step["file"], step["anchor"]["symbol"]
    committed = git.show(git.rev(), path)
    span = resolve(committed, symbol, path) if committed is not None else None
    if not span:
        return f"{symbol} is not committed yet"
    current = Reader(git).read(path)
    if fingerprint(committed, span) != fingerprint(current, resolve(current, symbol, path)):
        return f"{symbol} has uncommitted changes"
    return None


def add_step(tour, git, file, symbol, explanation, checkpoint=None, answer=None, fade=None, position=None,
             review=True):
    """Add a step to a tour and save it. Returns (step number, step, why it is not reviewed or None)."""
    steps = tour["data"].setdefault("steps", [])
    position = len(steps) + 1 if position is None else position
    if not 1 <= position <= len(steps) + 1:
        raise UserError(f"--position must be from 1 to {len(steps) + 1}")
    path = repo_path(git.root, file)
    if Path(path).suffix.lower() not in LANG_BY_EXT:
        raise UserError(f"symbols cannot be found in {path}; supported: {' '.join(LANG_BY_EXT)}. "
                        f"Steps for other files can be recorded with CodeTour")
    span = resolve(Reader(git).read(path), symbol, path)
    if not span:
        raise UserError(f"symbol {symbol} not found in {path}; for a method, use Class.method")
    if explanation == "-":
        explanation = sys.stdin.read()
    elif explanation is None and interactive():
        explanation = ask(f"Explain {symbol} to a newcomer: ")
    if not (explanation or "").strip():
        raise UserError("the explanation is empty; give it after the symbol, or use '-' to read it from stdin")
    step = {"file": path, "line": span[0], "description": explanation.strip(), "anchor": {"symbol": symbol}}
    if checkpoint:
        step["checkpoint"] = {"question": checkpoint, "answer": answer} if answer else checkpoint
    if fade is not None:
        step["fade"] = fade
    problem = why_not_reviewed(step, git) if review else "--unreviewed"
    if not problem:
        mark_reviewed(step, git, git.rev(short=True))
    steps.insert(position - 1, step)
    save_tour(tour)
    return position, step, problem


# ==========================================================================
# suggest-anchors
# ==========================================================================
def tour_history(tour, git):
    """[(commit, {(file, line) of each step})] for the commits that changed the tour file, newest first."""
    out = git.run("log", "--follow", "--format=%x00%H", "--name-only", "--", str(tour["path"].resolve()),
                  check=False).stdout
    history = []
    for entry in out.split("\0")[1:]:
        rev, *names = entry.split("\n")
        name = next((n for n in names if n), None)
        try:
            steps = json.loads(git.run("show", f"{rev}:{name}").stdout).get("steps", [])
            history.append((rev, {(s.get("file"), s.get("line")) for s in steps}))
        except (RuntimeError, ValueError, AttributeError):  # deleted, or not a tour at the time
            break
    return history


def recorded_at(tour, step, git, history):
    """The commit whose code the step's line number refers to, or None for the working tree."""
    ref = tour["data"].get("ref")  # CodeTour: the commit, tag, or branch a tour is tied to. A branch moves.
    if isinstance(ref, str) and git.rev(ref) and git.run("show-ref", "--verify", "--quiet", f"refs/heads/{ref}",
                                                         check=False).returncode:
        return git.rev(ref)
    found = None
    for rev, steps in history:
        if (step["file"], step["line"]) not in steps:
            break
        found = rev
    return found


def suggest_anchor(tour, step, git, history):
    """Return (symbol, where it is now), or (None, why no anchor is proposed)."""
    path, line = step["file"], step.get("line")
    if not isinstance(line, int):
        return None, "no line number to start from"
    current = Reader(git).read(path)
    if current is None:
        return None, f"file {path} not found"
    rev = recorded_at(tour, step, git, history)
    source = git.show(rev, path) if rev else current
    if source is None:
        return None, f"{path} did not exist at {rev[:12]}, where line {line} was recorded"
    symbol, problem = enclosing_symbol(source, line, path)
    if not symbol:
        return None, problem
    span = resolve(current, symbol, path)
    if not span:
        return None, f"{symbol}, which line {line} was recorded for, no longer exists"
    if enclosing_symbol(current, span[0], path)[0] != symbol or \
            declared(current, symbol, path) != declared(source, symbol, path):
        return None, f"{symbol} is declared more than once, or differently since line {line} was recorded"
    where = f"line {span[0]}" if span[0] == span[1] else f"lines {span[0]}-{span[1]}"
    was = resolve(source, symbol, path)
    return symbol, where + (f"; moved since line {line} was recorded" if was[0] != span[0] else "")


def declared(source, symbol, path):
    """How many times `symbol` is declared in `source`."""
    lang = LANG_BY_EXT[Path(path).suffix.lower()]
    found = declarations_python(source) if lang == "python" else \
        declarations_braced(source, lang, _line_starts(source, lang))
    return sum(d[0] == symbol for d in found)


def suggest_anchors(tours, git, numbers=None, apply=False):
    """Propose anchors for steps without one, and add them if `apply`. Returns how many there are.

    Never marks a step as reviewed: a maintainer has to confirm the explanation first."""
    proposed, skipped, shared = {}, 0, []
    for t in tours:
        steps, history, symbols = t["data"].get("steps", []), None, {}
        for i, step in enumerate(steps, start=1):
            if not step.get("file"):
                continue
            symbol = (step.get("anchor") or {}).get("symbol")
            if not symbol and (not numbers or i in numbers):
                history = tour_history(t, git) if history is None else history
                symbol, message = suggest_anchor(t, step, git, history)
                place = step["file"] + (f":{step['line']}" if step.get("line") else "")
                verb = "skip" if not symbol else "anchored" if apply else "propose"
                print(f"{verb:<9} {t['path'].name} step {i:<3} {place}  "
                      + (f"{symbol} ({message})" if symbol else message))
                if symbol:
                    proposed.setdefault(t["id"], []).append(i)
                    if apply:
                        step["anchor"] = {"symbol": symbol}
                else:
                    skipped += 1
            if symbol:
                symbols.setdefault((step["file"], symbol), []).append(i)
        shared += [(t, symbol, same) for (_, symbol), same in symbols.items()
                   if len(same) > 1 and set(same) & set(proposed.get(t["id"], []))]
        if apply and t["id"] in proposed:
            save_tour(t)
    count = sum(map(len, proposed.values()))
    if not count and not skipped:
        print("nothing to do: every step with a file has an anchor")
        return 0
    print(f"summary: {count} {'anchored' if apply else 'proposed'}, {skipped} skipped")
    for t, symbol, same in shared:
        listed = ", ".join(map(str, same[:-1])) + f" and {same[-1]}"
        print(f"note: {t['path'].name} steps {listed} share {symbol}; "
              f"'learntour sync' would move them to the same line")
    if count and git.run("rev-parse", "--is-shallow-repository", check=False).stdout.strip() == "true":
        print("note: this clone lacks older commits, so check that each symbol is the one its step explains")
    if count and apply:
        print("next: confirm that each explanation matches its symbol, then record it "
              "('check --strict' fails until you do):")
        for tour_id, done in proposed.items():
            print(f"  learntour review {tour_id} " + " ".join(f"--step {i}" for i in done))
    return count


# ==========================================================================
# init
# ==========================================================================
def ci_workflow(options=""):
    minor = ".".join(VERSION.split(".")[:2])
    return CI_WORKFLOW.replace("@VERSION@", minor).replace("@OPTIONS@", options)


def write_new(root, path, text):
    """Create a file unless it exists, and say which happened. Returns whether it was created."""
    target = Path(root) / path
    if target.exists():
        print(f"kept      {path} (already exists)")
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    print(f"created   {path}")
    return True


def init_vscode(git, tours_rel):
    """Tell the CodeTour extension about a folder it does not look in by itself."""
    path, key = ".vscode/settings.json", "codetour.customTourDirectory"
    target = Path(git.root) / path
    line = f'"{key}": {json.dumps(tours_rel)}'
    if not target.exists():
        write_new(git.root, path, "{\n  " + line + "\n}\n")
    else:  # may contain comments and the user's formatting, so it is never rewritten
        text = target.read_text(encoding="utf-8", errors="replace")
        if re.search(rf'^\s*{re.escape(line)}', text, re.M):
            print(f"kept      {path} (already set up)")
            return
        print(f"to do     {path} already exists; add this line so that CodeTour finds the tours:\n"
              f"            {line}")
    if git.run("check-ignore", "-q", path, check=False).returncode == 0:
        print(f"note      git ignores {path}, so other people need the setting too")


def init(git, tours, tours_rel, chosen, yes=False, ci=True):
    """Set up a repository. Never overwrites a file; existing tours change only with the user's agreement."""
    root = Path(git.root)
    if git.run("rev-parse", "--git-dir", check=False).returncode:
        raise UserError(f"{root.resolve()} is not in a git repository; run 'git init' first")
    if not tours and not chosen:
        for other in CODETOUR_DIRS:
            if any((root / other).glob("*.tour")):
                raise UserError(f"found CodeTour tours in {other}. To use them: learntour --tours {other} init. "
                                f"To start a separate set: learntour --tours {tours_rel} init")

    if tours:
        plain = [t for t in tours if "learning" not in t["data"]]
        print(f"found     {len(tours)} tours in {tours_rel}, {len(plain)} without learning metadata")
        if plain and (yes or interactive() and ask("Add learning metadata to them? CodeTour can still play them. "
                                                   "[y/N] ").lower() in ("y", "yes")):
            for t in plain:
                objectives = None
                if not yes:
                    print(f"{t['path'].name}: {t['data'].get('title', '')}")
                    objectives = ask_objectives()
                t["data"]["learning"] = {"id": t["id"], **({"objectives": objectives} if objectives else {})}
            for t in plain:
                save_tour(t)
                print(f"upgraded  {tours_rel}/{t['path'].name}")
        elif plain:
            print("          left unchanged; run 'learntour init --yes' to add it")
    else:
        if interactive():
            print("Starter tour: Overview")
        new_tour(tours, root / tours_rel, "Overview", level="beginner")
        print(f"created   {tours_rel}/overview.tour")

    if Path(tours_rel).as_posix().rstrip("/") not in CODETOUR_DIRS:
        init_vscode(git, tours_rel)
    if ci and git.prefix:
        print(f"skipped   the CI workflow: GitHub reads workflows only at the top of the repository. "
              f"Run 'learntour --repo {git.prefix.rstrip('/')} check' in yours")
    elif ci:
        options = f" --tours {tours_rel}" if tours_rel != default_tours(root) else ""
        write_new(root, ".github/workflows/learntour.yml", ci_workflow(options))

    if not tours:
        print('\nnext: learntour add overview FILE SYMBOL "explanation"')
        if ci and not git.prefix:
            print("The CI workflow fails until the tour has its first step.")
    else:
        print("\nnext: learntour check")


# ==========================================================================
# CLI
# ==========================================================================
def fail(message):
    print(f"error: {message}", file=sys.stderr)
    return 1


def default_tours(root):
    """.learn/tours, unless the repository only has CodeTour's .tours."""
    root = Path(root)
    return ".tours" if (root / ".tours").is_dir() and not (root / ".learn" / "tours").is_dir() else ".learn/tours"


def main(argv=None):
    try:
        return run_command(argv)
    except UserError as exc:
        return fail(exc)
    except KeyboardInterrupt:
        return 130


def run_command(argv):
    ap = argparse.ArgumentParser(prog="learntour", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", help="repository root (default: the git repository you are in)")
    ap.add_argument("--tours", help="tour directory relative to the repo (default: .learn/tours if it exists, "
                                    "else .tours if that exists)")
    ap.add_argument("--version", action="version", version=VERSION)
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init", help="set up a repository", description="Create the tour folder with a starter tour, "
                       "a CI workflow, and the VS Code setting that lets CodeTour find the tours. Existing files are "
                       "never overwritten.")
    i.add_argument("--yes", action="store_true", help="add learning metadata to existing CodeTour tours without "
                                                      "asking")
    i.add_argument("--no-ci", action="store_true", help="do not create .github/workflows/learntour.yml")
    n = sub.add_parser("new", help="create a tour", description="Create a tour without steps. In a terminal, "
                       "asks for the objectives, level, and prerequisites you do not give as options.")
    n.add_argument("title", help='for example "How a request is handled"')
    n.add_argument("--id", help="identifier and file name (default: made from the title)")
    n.add_argument("--objective", action="append", metavar="TEXT",
                   help="what the learner can do after the tour (repeatable)")
    n.add_argument("--level", choices=LEVELS)
    n.add_argument("--prerequisite", action="append", metavar="ID", help="tour to take first (repeatable)")
    a = sub.add_parser("add", help="add a step to a tour", description="Add a step that explains a symbol, and "
                       "mark it as reviewed at the current commit.")
    a.add_argument("tour", help="tour file name or id")
    a.add_argument("file", help="source file that contains the symbol")
    a.add_argument("symbol", help="what the step explains, for example Router.dispatch")
    a.add_argument("explanation", nargs="?", help="what the learner reads; '-' reads it from stdin "
                                                  "(default: ask, in a terminal)")
    a.add_argument("--checkpoint", metavar="QUESTION", help="question that tests understanding")
    a.add_argument("--answer", help="answer to the checkpoint")
    a.add_argument("--fade", type=int, metavar="N", help="hide the explanation from learners who have passed "
                                                         "N checkpoints")
    a.add_argument("--position", type=int, metavar="N", help="step number to insert at (default: at the end)")
    a.add_argument("--unreviewed", action="store_true", help="do not mark the step as reviewed, for example "
                                                             "because its text was generated")
    sub.add_parser("validate", help="check tour structure")
    c = sub.add_parser("check", help="compare steps with the code (for CI)")
    c.add_argument("--format", choices=["text", "text-all", "github", "json"], default="text")
    c.add_argument("--strict", action="store_true", help="also fail on stale or unreviewed steps")
    sg = sub.add_parser("suggest-anchors", help="propose anchors for steps that have only a line number",
                        description="For each step with only a line number, propose the innermost symbol around that "
                        "line, in the code the line was recorded for. Changes nothing without --apply.")
    sg.add_argument("tour", nargs="?", help="tour file name or id (default: all tours)")
    sg.add_argument("--step", type=int, action="append", help="step number (repeatable); needs a tour")
    sg.add_argument("--apply", action="store_true", help="add the proposed anchors; the steps still need a review")
    sub.add_parser("sync", help="update CodeTour line fields from anchors")
    r = sub.add_parser("review", help="mark steps reviewed")
    r.add_argument("tour", help="tour file name or id")
    r.add_argument("--step", type=int, action="append", help="step number (repeatable); default: all")
    r.add_argument("--at", default="HEAD", help="commit to record (default: HEAD)")
    rd = sub.add_parser("render", help="write CodeTour files adapted to a learner")
    rd.add_argument("--passed", type=int, default=0, help="checkpoints the learner has passed")
    rd.add_argument("--out", default=".tours-rendered")
    rp = sub.add_parser("replay", help="replay the check over history")
    rp.add_argument("--from", dest="start", required=True, help="commit the tours were reviewed at")
    rp.add_argument("--to", dest="end", default="HEAD")
    rp.add_argument("--every", type=int, default=1, help="check every Nth commit")
    rp.add_argument("--out", default="replay.csv")
    args = ap.parse_args(argv)
    if args.cmd == "add" and args.answer and not args.checkpoint:
        a.error("--answer needs --checkpoint")
    if args.cmd == "add" and args.fade is not None and args.fade < 1:
        a.error("--fade must be at least 1")

    if args.cmd == "suggest-anchors" and args.step and not args.tour:
        sg.error("--step needs a tour")

    args.repo = args.repo or find_root()
    git = Git(args.repo)
    tours_chosen = bool(args.tours)
    args.tours = args.tours or default_tours(args.repo)
    tour_dir = Path(args.repo) / args.tours
    tours = load_tours(tour_dir)

    if args.cmd == "init":
        init(git, tours, args.tours, tours_chosen, args.yes, not args.no_ci)
        return 0

    if args.cmd == "new":
        tour = new_tour(tours, tour_dir, args.title, args.id, args.objective, args.level, args.prerequisite)
        print(f"created {args.tours}/{tour['path'].name}")
        print(f'next: learntour add {tour["id"]} FILE SYMBOL "explanation"')
        return 0

    if not tours:
        return fail(f"no .tour files in {tour_dir}; create a tour with 'learntour init' or 'learntour new'")

    if args.cmd == "add":
        tour = find_tour(tours, args.tour)
        if not tour:
            raise UserError(f"no tour '{args.tour}'; existing tours: {', '.join(t['id'] for t in tours)}")
        number, step, problem = add_step(tour, git, args.file, args.symbol, args.explanation, args.checkpoint,
                                         args.answer, args.fade, args.position, not args.unreviewed)
        state = "not reviewed" if problem else f"reviewed at {step['reviewed']}"
        print(f"added step {number} to {tour['path'].name}: {step['file']}:{step['line']}, {state}")
        if problem:
            why = "once the explanation is confirmed" if args.unreviewed else f"after committing ({problem})"
            print(f"next: learntour review {tour['id']} --step {number}, {why}")
        return 0

    if args.cmd == "validate":
        problems = validate(tours, git)
        for level, msg in problems:
            print(f"{level}: {msg}")
        print(f"{len(tours)} tours, {sum(l == 'error' for l, _ in problems)} errors")
        return 1 if any(l == "error" for l, _ in problems) else 0

    if args.cmd == "check":
        results = check_tours(tours, Reader(git), git)
        report(results, args.format, args.tours, git.prefix)
        failing = {"broken"} | ({"stale", "unreviewed"} if args.strict else set())
        return 1 if any(r["status"] in failing for r in results) else 0

    if args.cmd == "suggest-anchors":
        if args.tour:
            tour = find_tour(tours, args.tour)
            if not tour:
                raise UserError(f"no tour '{args.tour}'; existing tours: {', '.join(t['id'] for t in tours)}")
            tours, total = [tour], len(tour["data"].get("steps", []))
            for i in args.step or []:
                if not 1 <= i <= total:
                    raise UserError(f"no step {i}: {tour['path'].name} has steps 1 to {total}")
        if suggest_anchors(tours, git, args.step, args.apply) and not args.apply:
            again = " ".join(["learntour", "suggest-anchors", *([args.tour] if args.tour else []),
                              *(f"--step {i}" for i in args.step or []), "--apply"])
            print(f"next: {again}")
        return 0

    if args.cmd == "sync":
        changed = 0
        reader = Reader(git)
        for t in tours:
            for step in t["data"].get("steps", []):
                symbol = (step.get("anchor") or {}).get("symbol")
                source = reader.read(step["file"]) if symbol and step.get("file") else None
                span = resolve(source, symbol, step["file"]) if source else None
                if span and step.get("line") != span[0]:
                    step["line"] = span[0]
                    changed += 1
            save_tour(t)
        print(f"updated {changed} line fields")
        return 0

    if args.cmd == "review":
        tour = find_tour(tours, args.tour)
        if not tour:
            return fail(f"no tour '{args.tour}'")
        rev = git.rev(args.at, short=True)
        if not rev:
            return fail(f"unknown commit {args.at}")
        steps = tour["data"].get("steps", [])
        chosen = args.step or range(1, len(steps) + 1)
        for i in chosen:
            if not 1 <= i <= len(steps):
                return fail(f"no step {i}: {tour['path'].name} has steps 1 to {len(steps)}")
        for i in chosen:
            if steps[i - 1].get("file"):
                mark_reviewed(steps[i - 1], git, rev)
        save_tour(tour)
        print(f"marked {len(list(chosen))} steps of {tour['path'].name} reviewed at {rev}")
        return 0

    if args.cmd == "render":
        names = render(tours, args.passed, Reader(git), Path(args.repo) / args.out)
        print(f"rendered {len(names)} tours for a learner with {args.passed} checkpoints passed: {', '.join(names)}")
        return 0

    if args.cmd == "replay":
        summary = replay(tours, git, args.start, args.end, args.every, args.out)
        print(json.dumps(summary, indent=2))
        return 0
    return 0


def _entry():
    """Console-script entry point (pip install)."""
    sys.exit(main())


if __name__ == "__main__":
    sys.exit(main())
