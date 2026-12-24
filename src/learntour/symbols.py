"""Find symbols in source code: where one is declared, and which one surrounds a line.

Python uses the ast module; the other languages use declaration patterns and brace matching.
"""
import ast
import re
from pathlib import Path

LANG_BY_EXT = {".py": "python", ".js": "js", ".jsx": "js", ".mjs": "js", ".cjs": "js", ".ts": "js",
               ".tsx": "js", ".java": "java", ".go": "go", ".rs": "rust"}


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


def declared(source, symbol, path):
    """How many times `symbol` is declared in `source`."""
    lang = LANG_BY_EXT[Path(path).suffix.lower()]
    found = declarations_python(source) if lang == "python" else \
        declarations_braced(source, lang, _line_starts(source, lang))
    return sum(d[0] == symbol for d in found)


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
