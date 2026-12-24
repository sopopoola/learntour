import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import learntour as lt  # noqa: E402

# --------------------------------------------------------------------------
# Symbol resolution
# --------------------------------------------------------------------------
PY = '''import os

TIMEOUT = 30

class Router:
    """Routes requests."""

    @staticmethod
    def helper():
        return 1

    def dispatch(self, request):
        handler = self.routes[request.path]
        return handler(request)

async def serve():
    pass
'''

JS = '''import x from "y";
// function dispatch() { not this }
export class Router {
  constructor() { this.routes = {}; }

  async dispatch(request) {
    const s = "}{";
    return this.routes[request.path](request);
  }

  helper() {
    dispatch(1);
  }
}

export function serve(port) {
  return port;
}

const handler = (req) => {
  return req;
};

const LIMIT = 10;
'''

JAVA = '''package app;

public class Router {
    private final Map<String, Handler> routes = new HashMap<>();

    public Router() {
        dispatch(null);
    }

    public Response dispatch(Request request) throws IOException {
        String s = "}";
        return routes.get(request.path()).handle(request);
    }

    static <T> List<T> helper(T x) {
        return List.of(x);
    }
}

interface Handler {
    Response handle(Request r);
}
'''

GO = '''package app

type Router struct {
	routes map[string]Handler
}

func (r *Router) Dispatch(req *Request) Response {
	s := "}"
	return r.routes[req.Path](req)
}

func NewRouter() *Router {
	return &Router{}
}

type ID int
'''

RUST = '''use std::collections::HashMap;

pub struct Router {
    routes: HashMap<String, Handler>,
}

impl Default for Router {
    fn default() -> Self { Router { routes: HashMap::new() } }
}

impl Router {
    pub fn dispatch<'a>(&self, req: &'a Request) -> Response {
        let c = '}';
        self.routes[&req.path](req)
    }
}

pub fn serve(port: u16) {
    println!("{}", port);
}
'''


def lines(src, span):
    return src.splitlines()[span[0] - 1:span[1]]


@pytest.mark.parametrize("src,path,symbol,first,last", [
    (PY, "a.py", "Router.dispatch", "def dispatch", "return handler(request)"),
    (PY, "a.py", "Router.helper", "@staticmethod", "return 1"),
    (PY, "a.py", "Router", "class Router:", "return handler(request)"),
    (PY, "a.py", "serve", "async def serve", "pass"),
    (PY, "a.py", "TIMEOUT", "TIMEOUT = 30", "TIMEOUT = 30"),
    (JS, "a.ts", "Router.dispatch", "async dispatch(request) {", "}"),
    (JS, "a.ts", "Router.helper", "helper() {", "}"),
    (JS, "a.ts", "serve", "export function serve", "}"),
    (JS, "a.ts", "handler", "const handler", "};"),
    (JS, "a.ts", "LIMIT", "const LIMIT = 10;", "const LIMIT = 10;"),
    (JAVA, "A.java", "Router", "public class Router {", "}"),
    (JAVA, "A.java", "Router.dispatch", "public Response dispatch", "}"),
    (JAVA, "A.java", "Router.helper", "static <T> List<T> helper", "}"),
    (JAVA, "A.java", "Router.Router", "public Router() {", "}"),
    (JAVA, "A.java", "Handler.handle", "Response handle(Request r);", "Response handle(Request r);"),
    (GO, "a.go", "Router.Dispatch", "func (r *Router) Dispatch", "}"),
    (GO, "a.go", "NewRouter", "func NewRouter", "}"),
    (GO, "a.go", "Router", "type Router struct {", "}"),
    (GO, "a.go", "ID", "type ID int", "type ID int"),
    (RUST, "a.rs", "Router.dispatch", "pub fn dispatch<'a>", "}"),
    (RUST, "a.rs", "Router.default", "fn default() -> Self", "HashMap::new() } }"),
    (RUST, "a.rs", "serve", "pub fn serve", "}"),
])
def test_resolve(src, path, symbol, first, last):
    span = lt.resolve(src, symbol, path)
    assert span, f"{symbol} not resolved"
    got = lines(src, span)
    assert got[0].strip().startswith(first), got
    assert got[-1].strip().endswith(last), got


def test_resolve_ignores_comments_and_calls():
    # The commented-out JS function and the call inside the Java constructor must not match.
    assert lines(JS, lt.resolve(JS, "Router.dispatch", "a.js"))[0].strip().startswith("async dispatch")
    assert lines(JAVA, lt.resolve(JAVA, "Router.dispatch", "A.java"))[0].strip().startswith("public Response")


JAVA_NESTED = """@Service public class Outer {
    Outer() {}

    static class Inner {
        int size;
        Inner(int size) { this.size = size; }
    }
}
"""


def test_java_type_name_is_the_type_not_its_constructor():
    def text(src, symbol):
        return [l.strip() for l in lines(src, lt.resolve(src, symbol, "A.java"))]

    # The whole class, including members declared before and after the constructor.
    router = text(JAVA, "Router")
    assert "private final Map<String, Handler> routes = new HashMap<>();" in router
    assert "return List.of(x);" in router
    assert text(JAVA, "Router.Router") == ["public Router() {", "dispatch(null);", "}"]

    assert text(JAVA_NESTED, "Outer") == [l.strip() for l in JAVA_NESTED.splitlines()]
    assert text(JAVA_NESTED, "Outer.Outer") == ["Outer() {}"]
    for inner in ("Inner", "Outer.Inner"):
        assert text(JAVA_NESTED, inner)[0] == "static class Inner {" and len(text(JAVA_NESTED, inner)) == 4
    for constructor in ("Inner.Inner", "Outer.Inner.Inner"):
        assert text(JAVA_NESTED, constructor) == ["Inner(int size) { this.size = size; }"]


def test_resolve_missing():
    assert lt.resolve(PY, "Router.missing", "a.py") is None
    assert lt.resolve(JS, "Nope", "a.js") is None
    assert lt.resolve("x = 1", "x", "a.txt") is None  # unsupported language


def test_fingerprint_ignores_formatting():
    a = "def f():\n    return 1\n"
    b = "def f():\n\n        return 1   \n"
    assert lt.fingerprint(a, (1, 2)) == lt.fingerprint(b, (1, 3))
    assert lt.fingerprint(a, (1, 2)) != lt.fingerprint("def f():\n    return 2\n", (1, 2))


# --------------------------------------------------------------------------
# Workflow on a real git history
# --------------------------------------------------------------------------
def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def commit(repo, msg):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    (r / "src").mkdir(parents=True)
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.email", "t@example.com")
    git(r, "config", "user.name", "T")
    (r / "src" / "router.py").write_text(PY)
    (r / "src" / "app.ts").write_text(JS)
    base = commit(r, "initial")
    (r / ".tours").mkdir()
    overview = {"$schema": "https://aka.ms/codetour-schema", "title": "Architecture overview",
                "learning": {"id": "overview", "objectives": ["Name the main components"], "level": "beginner"},
                "steps": [{"file": "src/router.py", "line": 5, "description": "The router.",
                           "anchor": {"symbol": "Router"}}]}
    lifecycle = {"$schema": "https://aka.ms/codetour-schema", "title": "Request lifecycle",
                 "learning": {"id": "lifecycle", "objectives": ["Trace one request"], "prerequisites": ["overview"],
                              "level": "beginner"},
                 "steps": [
                     {"file": "src/router.py", "line": 12, "description": "Every request enters here.",
                      "anchor": {"symbol": "Router.dispatch"}, "checkpoint": "Which handler serves /health?",
                      "fade": 2},
                     {"file": "src/app.ts", "line": 6, "description": "The TypeScript side.",
                      "anchor": {"symbol": "Router.dispatch"}, "fade": 1},
                     {"file": "src/app.ts", "line": 17, "description": "Entry point.",
                      "anchor": {"symbol": "serve"}, "checkpoint": {"question": "What port?", "answer": "the arg"}},
                     {"file": "src/router.py", "line": 3, "description": "Timeouts (line-based step)."},
                 ]}
    (r / ".tours" / "overview.tour").write_text(json.dumps(overview, indent=2))
    (r / ".tours" / "lifecycle.tour").write_text(json.dumps(lifecycle, indent=2))
    commit(r, "add tours")
    return r, base


def run(repo, *args):
    return lt.main(["--repo", str(repo), *args])


def statuses(repo):
    tours = lt.load_tours(repo / ".tours")
    return {(r["tour_id"], r["step"]): r["status"] for r in lt.check_tours(tours, lt.Reader(lt.Git(repo)), lt.Git(repo))}


def test_validate_and_cycles(repo, capsys):
    r, _ = repo
    assert run(r, "validate") == 0
    t = json.loads((r / ".tours" / "overview.tour").read_text())
    t["learning"]["prerequisites"] = ["lifecycle"]
    (r / ".tours" / "overview.tour").write_text(json.dumps(t))
    assert run(r, "validate") == 1
    assert "cycle" in capsys.readouterr().out


def test_check_lifecycle(repo, capsys):
    r, _ = repo
    s = statuses(r)
    assert s[("lifecycle", 1)] == "unreviewed" and s[("lifecycle", 4)] == "unanchored"
    assert run(r, "review", "lifecycle") == 0 and run(r, "review", "overview") == 0
    commit(r, "review tours")
    s = statuses(r)
    assert s[("lifecycle", 1)] == "ok" and s[("lifecycle", 2)] == "ok" and s[("overview", 1)] == "ok"

    # Moving code down only drifts the line; reformatting is not a change.
    src = (r / "src" / "router.py").read_text().replace("import os\n", "import os\nimport sys\n\n")
    src = src.replace("return handler(request)", "return   handler(request)")
    (r / "src" / "router.py").write_text(src)
    s = statuses(r)
    assert s[("lifecycle", 1)] == "drift"
    assert run(r, "sync") == 0
    assert statuses(r)[("lifecycle", 1)] == "ok"

    # Changing behavior makes the step stale; CI passes unless --strict.
    (r / "src" / "router.py").write_text(src.replace("self.routes[request.path]", "self.routes.get(request.path)"))
    assert statuses(r)[("lifecycle", 1)] == "stale"
    assert run(r, "check") == 0 and run(r, "check", "--strict") == 1

    # Renaming the symbol breaks the step; CI fails.
    (r / "src" / "app.ts").write_text(JS.replace("export function serve", "export function start"))
    assert statuses(r)[("lifecycle", 3)] == "broken"
    capsys.readouterr()
    assert run(r, "check", "--format", "github") == 1
    out = capsys.readouterr().out
    assert "::error" in out and "symbol serve not found" in out

    # Re-reviewing after updating the explanation clears the stale step.
    commit(r, "change dispatch")
    run(r, "review", "lifecycle", "--step", "1")
    assert statuses(r)[("lifecycle", 1)] == "ok"


def test_check_sees_changes_outside_a_java_constructor(repo):
    r, _ = repo
    (r / "src" / "Router.java").write_text(JAVA)
    tour = {"title": "Java", "steps": [
        {"file": "src/Router.java", "line": 3, "description": "The class.", "anchor": {"symbol": "Router"}},
        {"file": "src/Router.java", "line": 6, "description": "Setup.", "anchor": {"symbol": "Router.Router"}}]}
    (r / ".tours" / "java.tour").write_text(json.dumps(tour))
    commit(r, "add java")
    assert run(r, "review", "java") == 0
    assert statuses(r)[("java", 1)] == "ok" and statuses(r)[("java", 2)] == "ok"
    (r / "src" / "Router.java").write_text(JAVA.replace("return List.of(x);", "return null;"))
    assert statuses(r)[("java", 1)] == "stale"
    assert statuses(r)[("java", 2)] == "ok"


def test_rename_hint(repo):
    r, _ = repo
    run(r, "review", "lifecycle")
    commit(r, "review")
    git(r, "mv", "src/router.py", "src/routing.py")
    commit(r, "move router")
    tours = lt.load_tours(r / ".tours")
    res = lt.check_tours(tours, lt.Reader(lt.Git(r)), lt.Git(r))
    msg = next(x["message"] for x in res if x["tour_id"] == "lifecycle" and x["step"] == 1)
    assert "renamed to src/routing.py" in msg


def test_render_fading_and_order(repo):
    r, _ = repo
    run(r, "render", "--passed", "1", "--out", "out1")
    life = json.loads((r / "out1" / "lifecycle.tour").read_text())
    over = json.loads((r / "out1" / "overview.tour").read_text())
    assert over["isPrimary"] and over["nextTour"] == "Request lifecycle"
    assert "learning" not in life and "anchor" not in life["steps"][0]
    assert life["steps"][0]["description"].startswith("Every request")          # fade 2, passed 1: shown
    assert life["steps"][1]["description"].startswith("*Before reading on")     # fade 1, passed 1: faded
    assert "**Checkpoint:** Which handler" in life["steps"][0]["description"]
    assert "Take first" in life["description"]
    run(r, "render", "--passed", "2", "--out", "out2")
    life2 = json.loads((r / "out2" / "lifecycle.tour").read_text())
    assert life2["steps"][0]["description"].startswith("*Before reading on")


def test_replay(repo, tmp_path):
    r, _ = repo
    run(r, "review", "lifecycle")
    reviewed = commit(r, "review")
    (r / "README.md").write_text("docs")
    commit(r, "unrelated")
    (r / "src" / "router.py").write_text(PY.replace("self.routes[request.path]", "self.routes.get(request.path)"))
    commit(r, "change dispatch")
    (r / "src" / "app.ts").write_text(JS.replace("export function serve", "export function start"))
    commit(r, "rename serve")
    out = tmp_path / "replay.csv"
    summary = lt.replay(lt.load_tours(r / ".tours"), lt.Git(r), reviewed, "HEAD", 1, out)
    assert summary["commits_replayed"] == 3
    assert summary["first_flag_commit_index"]["lifecycle.tour#1"] == 2
    assert summary["first_flag_commit_index"]["lifecycle.tour#3"] == 3
    assert summary["flagged_broken_first"] == 1 and summary["flagged_stale_first"] == 1
    assert "change dispatch" in out.read_text()


def test_learn_folder_is_default(repo, capsys):
    r, _ = repo
    (r / ".learn").mkdir()
    (r / ".tours").rename(r / ".learn" / "tours")
    assert run(r, "validate") == 0
    assert "2 tours" in capsys.readouterr().out


# --------------------------------------------------------------------------
# Reviews that outlive their commit; running from anywhere in the repository
# --------------------------------------------------------------------------
def tour_json(repo, name, folder=".tours"):
    return json.loads((repo / folder / f"{name}.tour").read_text(encoding="utf-8"))


def squash_and_clone(repo, branch, dest):
    """Squash-merge `branch` into main, delete it, and clone: its commits no longer exist in the clone."""
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "--squash", branch)
    commit(repo, "squashed")
    git(repo, "branch", "-D", branch)
    subprocess.run(["git", "clone", "-q", "--no-local", str(repo), str(dest)], check=True, capture_output=True)
    return dest


def test_review_survives_squash_merge(repo, tmp_path, capsys):
    # The README's workflow: change the code on a branch, re-review the step there, squash-merge.
    r, _ = repo
    git(r, "checkout", "-q", "-b", "feature")
    changed = PY.replace("self.routes[request.path]", "self.routes.get(request.path)")
    (r / "src" / "router.py").write_text(changed)
    commit(r, "change dispatch")
    run(r, "review", "overview")
    run(r, "review", "lifecycle")
    commit(r, "review tours")
    clone = squash_and_clone(r, "feature", tmp_path / "clone")
    reviewed = tour_json(clone, "lifecycle")["steps"][0]["reviewed"]
    assert lt.Git(clone).rev(reviewed) is None  # the reviewed commit really is gone
    assert run(clone, "validate") == 0
    assert statuses(clone)[("lifecycle", 1)] == "ok"

    # Later changes are still noticed, without the commit to compare against.
    (clone / "src" / "router.py").write_text("import sys\n" + changed)
    assert statuses(clone)[("lifecycle", 1)] == "drift"
    (clone / "src" / "router.py").write_text(changed.replace("handler(request)", "handler(request, 1)"))
    assert statuses(clone)[("lifecycle", 1)] == "stale"


def test_missing_commit_without_fingerprint(repo, capsys):
    # Without a fingerprint (for example, 'reviewed' written by hand), a missing commit is still an error where it matters.
    r, _ = repo
    path = r / ".tours" / "lifecycle.tour"
    data = tour_json(r, "lifecycle")
    data["steps"][3]["reviewed"] = "0123456789ab"  # line-based step: the commit is never compared
    path.write_text(json.dumps(data))
    assert run(r, "validate") == 0
    assert "warning: lifecycle.tour step 4" in capsys.readouterr().out
    data["steps"][0]["reviewed"] = "0123456789ab"
    path.write_text(json.dumps(data))
    assert run(r, "validate") == 1
    assert statuses(r)[("lifecycle", 1)] == "unreviewed"


def test_review_replaces_fingerprint(repo):
    r, base = repo
    run(r, "review", "lifecycle")
    step = tour_json(r, "lifecycle")["steps"][0]
    assert step["fingerprint"] and "fingerprint" not in tour_json(r, "lifecycle")["steps"][3]
    # Reviewing where the symbol does not resolve must not keep the old fingerprint.
    (r / "src" / "router.py").write_text(PY.replace("def dispatch", "def send"))
    commit(r, "rename")
    run(r, "review", "lifecycle", "--step", "1")
    assert "fingerprint" not in tour_json(r, "lifecycle")["steps"][0]


def test_render_drops_fingerprint(repo):
    r, _ = repo
    run(r, "review", "lifecycle")
    run(r, "render", "--out", "out")
    assert "fingerprint" not in (r / "out" / "lifecycle.tour").read_text()


@pytest.mark.parametrize("step", ["0", "-1", "99"])
def test_review_rejects_unknown_step(repo, capsys, step):
    r, _ = repo
    before = (r / ".tours" / "lifecycle.tour").read_text()
    assert run(r, "review", "lifecycle", "--step", "1", "--step", step) == 1
    assert "has steps 1 to 4" in capsys.readouterr().err
    assert (r / ".tours" / "lifecycle.tour").read_text() == before


def test_runs_from_a_subfolder(repo, monkeypatch, capsys):
    r, _ = repo
    monkeypatch.chdir(r / "src")
    assert lt.main(["review", "lifecycle"]) == 0
    assert lt.main(["check"]) == 0
    assert "lifecycle.tour step 1" not in capsys.readouterr().out


def test_repo_option_can_name_a_subfolder(repo):
    # A package inside a larger repository, with its own tours.
    r, _ = repo
    (r / "src" / ".tours").mkdir()
    (r / "src" / ".tours" / "pkg.tour").write_text(json.dumps({"title": "Pkg", "steps": [
        {"file": "router.py", "description": "d", "anchor": {"symbol": "Router"}}]}))
    run(r / "src", "review", "pkg")
    assert statuses(r / "src") == {("pkg", 1): "ok"}


def test_no_tours_message(tmp_path, capsys):
    git(tmp_path, "init", "-q")
    assert run(tmp_path, "check") == 1
    assert "learntour init" in capsys.readouterr().err


def test_file_that_is_not_utf8(repo):
    r, _ = repo
    (r / "src" / "router.py").write_bytes(PY.replace("Routes requests", "Verteilt für").encode("latin-1"))
    commit(r, "latin-1")
    run(r, "review", "lifecycle")
    assert statuses(r)[("lifecycle", 1)] == "ok"


# --------------------------------------------------------------------------
# Creating tours
# --------------------------------------------------------------------------
@pytest.fixture
def fresh(tmp_path):
    """A repository with code and no tours."""
    r = tmp_path / "fresh"
    (r / "src").mkdir(parents=True)
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.email", "t@example.com")
    git(r, "config", "user.name", "T")
    (r / "src" / "router.py").write_text(PY)
    commit(r, "initial")
    return r


@pytest.fixture
def terminal(monkeypatch):
    """Answer prompts as if typed in a terminal; fails if a prompt has no answer."""
    def answers(*lines):
        lines = list(lines)
        monkeypatch.setattr("learntour.author.interactive", lambda: True)
        monkeypatch.setattr("builtins.input", lambda prompt="": lines.pop(0))
        return lines
    return answers


@pytest.fixture(autouse=True)
def no_prompts(monkeypatch):
    """Tests behave like CI, whether or not pytest itself runs in a terminal."""
    monkeypatch.setattr("learntour.author.interactive", lambda: False)


def test_new_with_options(fresh, capsys):
    assert run(fresh, "new", "Overview", "--objective", "Name the parts") == 0
    assert run(fresh, "new", "How a request is handled", "--level", "beginner", "--prerequisite", "overview",
               "--objective", "Trace a request", "--objective", "Find a handler") == 0
    assert "learntour add how-a-request-is-handled" in capsys.readouterr().out
    assert tour_json(fresh, "how-a-request-is-handled", ".learn/tours") == {
        "$schema": "https://aka.ms/codetour-schema", "title": "How a request is handled",
        "learning": {"id": "how-a-request-is-handled", "objectives": ["Trace a request", "Find a handler"],
                     "prerequisites": ["overview"], "level": "beginner"},
        "steps": []}


def test_new_asks_for_what_is_missing(fresh, terminal, capsys):
    run(fresh, "new", "Overview")
    left = terminal("Trace a request", "Find a handler", "", "expert", "Beginner", "nope", "overview")
    assert run(fresh, "new", "Requests") == 0
    assert left == []
    assert tour_json(fresh, "requests", ".learn/tours")["learning"] == {
        "id": "requests", "objectives": ["Trace a request", "Find a handler"], "prerequisites": ["overview"],
        "level": "beginner"}
    # Values given as options are not asked for again.
    left = terminal()
    assert run(fresh, "new", "Third", "--objective", "x", "--level", "advanced", "--prerequisite", "overview") == 0


def test_new_answers_can_be_blank(fresh, terminal):
    terminal("", "")
    assert run(fresh, "new", "Overview") == 0
    assert tour_json(fresh, "overview", ".learn/tours")["learning"] == {"id": "overview"}


@pytest.mark.parametrize("args,message", [
    (["Overview"], "already exists"),
    (["Other", "--id", "overview"], "already exists"),
    (["Other", "--prerequisite", "nope"], "unknown prerequisite 'nope'; existing tours: overview"),
    (["Other", "--id", "../evil"], "cannot be a tour id"),
    (["???"], "choose one with --id"),
    ([" "], "title is empty"),
])
def test_new_errors_write_nothing(fresh, capsys, args, message):
    run(fresh, "new", "Overview")
    assert run(fresh, "new", *args) == 1
    assert message in capsys.readouterr().err
    assert [p.name for p in (fresh / ".learn" / "tours").iterdir()] == ["overview.tour"]


def test_new_uses_existing_codetour_folder(repo):
    r, _ = repo
    assert run(r, "new", "Third") == 0
    assert (r / ".tours" / "third.tour").is_file() and not (r / ".learn").exists()


def test_new_keeps_non_latin_titles(fresh):
    assert run(fresh, "new", "Обзор проекта") == 0
    assert (fresh / ".learn" / "tours" / "обзор-проекта.tour").is_file()


def test_ctrl_c_writes_nothing(fresh, terminal, monkeypatch):
    terminal()

    def interrupt(prompt=""):
        raise KeyboardInterrupt
    monkeypatch.setattr("builtins.input", interrupt)
    assert run(fresh, "new", "Overview") == 130
    assert not (fresh / ".learn").exists()


def test_add_is_reviewed_and_passes_check(fresh, capsys):
    run(fresh, "new", "Overview", "--objective", "Name the parts")
    assert run(fresh, "validate") == 1  # no steps yet
    assert run(fresh, "add", "overview", "src/router.py", "Router.dispatch", "Requests enter here.",
               "--checkpoint", "Where next?", "--answer", "The handler", "--fade", "2") == 0
    head = git(fresh, "rev-parse", "HEAD")[:12]
    assert f"added step 1 to overview.tour: src/router.py:12, reviewed at {head}" in capsys.readouterr().out
    step = tour_json(fresh, "overview", ".learn/tours")["steps"][0]
    assert step.pop("fingerprint")
    assert step == {"file": "src/router.py", "line": 12, "description": "Requests enter here.",
                    "anchor": {"symbol": "Router.dispatch"},
                    "checkpoint": {"question": "Where next?", "answer": "The handler"}, "fade": 2, "reviewed": head}
    assert run(fresh, "validate") == 0 and run(fresh, "check", "--strict") == 0


def test_add_position(fresh):
    run(fresh, "new", "Overview")
    for symbol in ("Router", "serve"):
        run(fresh, "add", "overview", "src/router.py", symbol, "x")
    assert run(fresh, "add", "overview", "src/router.py", "TIMEOUT", "x", "--position", "1") == 0
    steps = tour_json(fresh, "overview", ".learn/tours")["steps"]
    assert [s["anchor"]["symbol"] for s in steps] == ["TIMEOUT", "Router", "serve"]


def test_add_uncommitted_code_is_not_reviewed(fresh, capsys):
    run(fresh, "new", "Overview")
    # A change elsewhere in the file does not matter; a change to the symbol does.
    changed = PY.replace("TIMEOUT = 30", "TIMEOUT = 60")
    (fresh / "src" / "router.py").write_text(changed)
    (fresh / "src" / "new.py").write_text("def f():\n    pass\n")
    run(fresh, "add", "overview", "src/router.py", "serve", "x")
    assert "not reviewed" not in capsys.readouterr().out
    run(fresh, "add", "overview", "src/router.py", "TIMEOUT", "x")
    assert "TIMEOUT has uncommitted changes" in capsys.readouterr().out
    run(fresh, "add", "overview", "src/new.py", "f", "x")
    out = capsys.readouterr().out
    assert "f is not committed yet" in out and "learntour review overview --step 3" in out
    assert ["reviewed" in s for s in tour_json(fresh, "overview", ".learn/tours")["steps"]] == [True, False, False]


def test_add_before_the_first_commit(tmp_path, capsys):
    git(tmp_path, "init", "-q")
    (tmp_path / "a.py").write_text(PY)
    run(tmp_path, "new", "Overview")
    assert run(tmp_path, "add", "overview", "a.py", "serve", "x") == 0
    assert "there is no commit yet" in capsys.readouterr().out


def test_add_unreviewed(fresh, capsys):
    run(fresh, "new", "Overview")
    assert run(fresh, "add", "overview", "src/router.py", "serve", "generated", "--unreviewed") == 0
    assert "once the explanation is confirmed" in capsys.readouterr().out
    assert run(fresh, "check", "--strict") == 1


def test_add_explanation_from_stdin_or_prompt(fresh, terminal, monkeypatch):
    import io
    run(fresh, "new", "Overview")
    monkeypatch.setattr("sys.stdin", io.StringIO("Two\nlines\n"))
    assert run(fresh, "add", "overview", "src/router.py", "serve", "-") == 0
    terminal("Typed")
    assert run(fresh, "add", "overview", "src/router.py", "serve") == 0
    steps = tour_json(fresh, "overview", ".learn/tours")["steps"]
    assert [s["description"] for s in steps] == ["Two\nlines", "Typed"]


def test_add_file_relative_to_current_folder(fresh, monkeypatch):
    run(fresh, "new", "Overview")
    monkeypatch.chdir(fresh / "src")
    assert lt.main(["add", "overview", "router.py", "serve", "x"]) == 0
    assert lt.main(["add", "overview", "src/router.py", "serve", "x"]) == 0
    assert lt.main(["add", "overview", str(fresh / "src" / "router.py"), "serve", "x"]) == 0
    steps = tour_json(fresh, "overview", ".learn/tours")["steps"]
    assert [s["file"] for s in steps] == ["src/router.py"] * 3


@pytest.mark.parametrize("args,message", [
    (["nope", "src/router.py", "serve", "x"], "no tour 'nope'; existing tours: overview"),
    (["overview", "src/nope.py", "serve", "x"], "no file src/nope.py"),
    (["overview", "../outside.py", "f", "x"], "no file ../outside.py"),
    (["overview", "src/router.py", "nope", "x"], "symbol nope not found"),
    (["overview", "notes.md", "nope", "x"], "symbols cannot be found in notes.md"),
    (["overview", "src/router.py", "serve"], "explanation is empty"),
    (["overview", "src/router.py", "serve", " "], "explanation is empty"),
    (["overview", "src/router.py", "serve", "x", "--position", "3"], "from 1 to 1"),
])
def test_add_errors_write_nothing(fresh, capsys, args, message):
    (fresh / "notes.md").write_text("# Notes\n")
    (fresh.parent / "outside.py").write_text("def f(): pass\n")
    run(fresh, "new", "Overview")
    before = (fresh / ".learn" / "tours" / "overview.tour").read_text()
    assert run(fresh, "add", *args) == 1
    assert message in capsys.readouterr().err
    assert (fresh / ".learn" / "tours" / "overview.tour").read_text() == before


@pytest.mark.parametrize("options", [["--answer", "x"], ["--fade", "0"]])
def test_add_rejects_bad_options(fresh, options):
    run(fresh, "new", "Overview")
    with pytest.raises(SystemExit):
        run(fresh, "add", "overview", "src/router.py", "serve", "x", *options)


# --------------------------------------------------------------------------
# init
# --------------------------------------------------------------------------
def files(repo):
    return {p.relative_to(repo).as_posix(): p.read_bytes() for p in repo.rglob("*")
            if p.is_file() and ".git" not in p.relative_to(repo).parts}


def test_init_fresh_then_add_passes_check(fresh, capsys):
    before = files(fresh)
    assert run(fresh, "init") == 0
    assert set(files(fresh)) - set(before) == {
        ".learn/tours/overview.tour", ".github/workflows/learntour.yml", ".vscode/settings.json"}
    assert json.loads((fresh / ".vscode" / "settings.json").read_text()) == {
        "codetour.customTourDirectory": ".learn/tours"}
    out = capsys.readouterr().out
    assert "learntour add overview FILE SYMBOL" in out and "fails until" in out
    assert run(fresh, "add", "overview", "src/router.py", "Router", "The router.") == 0
    assert run(fresh, "validate") == 0 and run(fresh, "check", "--strict") == 0


def test_init_twice_changes_nothing(fresh, capsys):
    run(fresh, "init")
    before = files(fresh)
    assert run(fresh, "init") == 0
    assert files(fresh) == before
    assert "to do" not in capsys.readouterr().out


def test_init_from_a_subfolder(fresh, monkeypatch):
    monkeypatch.chdir(fresh / "src")
    assert lt.main(["init"]) == 0
    assert (fresh / ".learn" / "tours" / "overview.tour").is_file() and not (fresh / "src" / ".learn").exists()


def test_init_never_edits_vscode_settings(fresh, capsys):
    (fresh / ".vscode").mkdir()
    settings = '{\n  // my comment\n  "editor.tabSize": 2,\n}\n'
    (fresh / ".vscode" / "settings.json").write_text(settings)
    (fresh / ".gitignore").write_text(".vscode/\n")
    assert run(fresh, "init", "--no-ci") == 0
    assert (fresh / ".vscode" / "settings.json").read_text() == settings
    out = capsys.readouterr().out
    assert '"codetour.customTourDirectory": ".learn/tours"' in out and "git ignores .vscode/settings.json" in out
    assert not (fresh / ".github").exists() and "fails until" not in out


@pytest.fixture
def codetour(fresh):
    """A repository with tours recorded by CodeTour, one of them already upgraded."""
    (fresh / ".tours").mkdir()
    for name, extra in (("intro", {}), ("done", {"learning": {"id": "finished"}})):
        (fresh / ".tours" / f"{name}.tour").write_text(json.dumps(
            {"title": name, "isPrimary": True, **extra, "steps": [{"file": "src/router.py", "line": 5,
                                                                  "description": "d"}]}))
    return fresh


def test_init_leaves_codetour_tours_alone_without_agreement(codetour, terminal, capsys):
    before = files(codetour)
    assert run(codetour, "init", "--no-ci") == 0
    terminal("")
    assert run(codetour, "init", "--no-ci") == 0
    assert files(codetour) == before  # in particular, no .learn/tours, which would hide .tours
    assert "2 tours in .tours, 1 without" in capsys.readouterr().out


def test_init_upgrades_codetour_tours_in_place(codetour, terminal):
    terminal("y", "Find the router", "")
    assert run(codetour, "init") == 0
    intro = tour_json(codetour, "intro")
    assert intro["learning"] == {"id": "intro", "objectives": ["Find the router"]}
    assert intro["isPrimary"] and intro["steps"][0]["line"] == 5
    assert tour_json(codetour, "done")["learning"] == {"id": "finished"}
    assert not (codetour / ".vscode").exists()  # CodeTour finds .tours by itself
    assert "--tours" not in (codetour / ".github" / "workflows" / "learntour.yml").read_text()


def test_init_yes_does_not_ask(codetour):
    assert run(codetour, "init", "--yes") == 0
    assert tour_json(codetour, "intro")["learning"] == {"id": "intro"}


def test_init_other_codetour_folder(codetour, capsys):
    (codetour / ".github").mkdir()
    (codetour / ".tours").rename(codetour / ".github" / "tours")
    before = files(codetour)
    assert run(codetour, "init") == 1
    assert "learntour --tours .github/tours init" in capsys.readouterr().err
    assert files(codetour) == before
    assert run(codetour, "--tours", ".github/tours", "init") == 0
    assert "learntour --tours .github/tours check" in (
        codetour / ".github" / "workflows" / "learntour.yml").read_text()


def test_init_outside_git(tmp_path, capsys):
    assert run(tmp_path, "init") == 1
    assert "git init" in capsys.readouterr().err and not list(tmp_path.iterdir())


def test_init_package_in_a_larger_repository(fresh, capsys):
    assert run(fresh / "src", "init") == 0
    assert "learntour --repo src check" in capsys.readouterr().out
    assert not (fresh / "src" / ".github").exists()


def test_example_workflow_is_the_one_init_writes():
    example = Path(__file__).resolve().parents[1] / "examples" / "ci" / "learntour.yml"
    assert example.read_text(encoding="utf-8") == lt.ci_workflow()


@pytest.mark.parametrize("version, installs", [
    ("0.3.0", "==0.3.*"), ("0.3.1.dev0", "==0.3.*"), ("0.3.0.dev0", "==0.2.*"), ("1.0.0.dev0", "<1")])
def test_workflow_installs_a_version_that_is_released(monkeypatch, version, installs):
    monkeypatch.setattr("learntour.author.VERSION", version)
    assert f'pip install "learntour{installs}"' in lt.ci_workflow()


# --------------------------------------------------------------------------
# GitHub annotations
# --------------------------------------------------------------------------
def test_github_format_prints_only_annotations(repo, capsys):
    r, _ = repo
    run(r, "review", "lifecycle")
    (r / "src" / "app.ts").write_text(JS.replace("export function serve", "export function start"))
    capsys.readouterr()
    assert run(r, "check", "--format", "github") == 1
    out = capsys.readouterr().out.splitlines()
    # lifecycle 3 is broken, 4 has no anchor, overview 1 was never reviewed; the ok steps are not listed.
    assert [line.split(" ")[0] for line in out] == ["::error", "::warning", "::warning"]
    assert out[0].startswith("::error file=src/app.ts,line=17,title=LearnTour broken::lifecycle.tour step 3: ")


def test_github_format_names_files_from_the_top_of_the_repository(repo, capsys):
    r, _ = repo
    run(r / "src", "new", "Pkg")
    run(r / "src", "add", "pkg", "router.py", "serve", "x", "--unreviewed")
    capsys.readouterr()
    run(r / "src", "check", "--format", "github")
    assert "file=src/router.py," in capsys.readouterr().out


def test_annotation_escaping():
    assert lt.annotation("error", "50%\nof a::b", file="a,b:c.py") == "::error file=a%2Cb%3Ac.py::50%25%0Aof a::b"


# --------------------------------------------------------------------------
# suggest-anchors
# --------------------------------------------------------------------------
def at(src, text):
    """The number of the first line that contains `text`."""
    return next(i for i, line in enumerate(src.splitlines(), start=1) if text in line)


@pytest.mark.parametrize("src,path,text,symbol", [
    (PY, "a.py", "return handler(request)", "Router.dispatch"),
    (PY, "a.py", "@staticmethod", "Router.helper"),
    (PY, "a.py", '"""Routes requests."""', "Router"),
    (PY, "a.py", "TIMEOUT", "TIMEOUT"),
    (JS, "a.ts", "return this.routes", "Router.dispatch"),
    (JS, "a.ts", "const s =", "Router.dispatch"),  # a local variable is not worth an anchor
    (JS, "a.ts", "constructor()", "Router.constructor"),
    (JS, "a.ts", "export class Router", "Router"),
    (JS, "a.ts", "// function dispatch", "Router"),  # a comment belongs to the declaration below it
    (JS, "a.ts", "return port", "serve"),
    (JS, "a.ts", "return req;", "handler"),
    (JAVA, "A.java", "dispatch(null)", "Router.Router"),
    (JAVA, "A.java", "return routes.get", "Router.dispatch"),
    (JAVA, "A.java", "return List.of", "Router.helper"),
    (JAVA, "A.java", "Response handle", "Handler.handle"),
    (JAVA, "A.java", "private final Map", "Router"),  # the class, not its constructor
    (JAVA, "A.java", "interface Handler", "Handler"),
    (JAVA_NESTED, "A.java", "@Service", "Outer"),
    (JAVA_NESTED, "A.java", "int size;", "Outer.Inner"),
    (JAVA_NESTED, "A.java", "this.size", "Outer.Inner.Inner"),
    (GO, "a.go", "return r.routes", "Router.Dispatch"),
    (GO, "a.go", "return &Router", "NewRouter"),
    (GO, "a.go", "routes map", "Router"),
    (RUST, "a.rs", "let c =", "Router.dispatch"),
    (RUST, "a.rs", "fn default", "Router.default"),
    (RUST, "a.rs", "println!", "serve"),
    (RUST, "a.rs", "routes: HashMap<String", "Router"),
])
def test_enclosing_symbol(src, path, text, symbol):
    line = at(src, text)
    found, problem = lt.enclosing_symbol(src, line, path)
    assert (found, problem) == (symbol, None)
    first, last = lt.resolve(src, symbol, path)
    assert first <= line <= last or first == line + 1


OVERLOADS = "class A {\n  int f(int x) {\n    return x;\n  }\n  int f(String s) {\n    return 1;\n  }\n}\n"
PROPERTY = "class A:\n    @property\n    def x(self):\n        return 1\n\n" \
           "    @x.setter\n    def x(self, v):\n        self.v = v\n"


@pytest.mark.parametrize("src,path,line,problem", [
    (PY, "a.py", 1, "not inside a named symbol"),
    (PY, "a.py", 99, "past the end"),
    (OVERLOADS, "A.java", 6, "A.f is declared more than once"),
    (PROPERTY, "a.py", 8, "A.x is declared more than once"),
    ("if True:\n    def f():\n        return 1\n", "a.py", 3, "f is declared where"),
    ("def f(:\n", "a.py", 1, "cannot be parsed"),
    ('app.get("/", () => {\n  const x = 1;\n});\n', "a.js", 2, "not inside a named symbol"),
    ('describe("x", function () {\n  go();\n});\n', "a.js", 2, "not inside a named symbol"),
    ("/*\nclass of things\n*/\ngo();\n", "a.js", 2, "not inside a named symbol"),
    ("class A {\n  run(\n    a,\n  ) {\n    go();\n  }\n}\n", "a.ts", 5, "inside A, in code"),
    ("struct S;\nimpl S {\n    // nothing yet\n}\n", "a.rs", 2, "S is declared more than once"),
])
def test_enclosing_symbol_skips_what_check_could_not_find(src, path, line, problem):
    found, why = lt.enclosing_symbol(src, line, path)
    assert found is None and problem in why


def test_enclosing_symbol_first_overload_is_fine():
    assert lt.enclosing_symbol(OVERLOADS, 3, "A.java") == ("A.f", None)


@pytest.mark.parametrize("src,path", [(PY, "a.py"), (JS, "a.ts"), (JAVA, "A.java"), (GO, "a.go"), (RUST, "a.rs")])
def test_every_suggestion_resolves(src, path):
    for line in range(1, len(src.splitlines()) + 1):
        symbol, problem = lt.enclosing_symbol(src, line, path)
        assert bool(symbol) != bool(problem)
        assert not symbol or lt.resolve(src, symbol, path)


def write_tour(repo, *steps, name="old", **extra):
    (repo / ".tours").mkdir(exist_ok=True)
    path = repo / ".tours" / f"{name}.tour"
    path.write_text(json.dumps({"title": name, **extra, "steps": [{"description": "d", **s} for s in steps]}))
    return path


def test_suggest_anchors_writes_nothing_without_apply(fresh, capsys):
    path = write_tour(fresh, {"file": "src/router.py", "line": 13}, {"file": "src/router.py", "line": 1})
    commit(fresh, "tour")
    before = path.read_bytes()
    assert run(fresh, "suggest-anchors") == 0
    out = capsys.readouterr().out
    assert "propose" in out and "src/router.py:13  Router.dispatch (lines 12-14)" in out
    assert "not inside a named symbol" in out and "summary: 1 proposed, 1 skipped" in out
    assert "suggest-anchors --apply" in out
    assert path.read_bytes() == before


def test_suggest_anchors_apply_adds_only_the_anchor(fresh, capsys):
    write_tour(fresh, {"file": "src/router.py", "line": 13}, {"description": "Welcome"},
               {"file": "src/router.py", "line": 5, "anchor": {"symbol": "Router"}}, isPrimary=True)
    commit(fresh, "tour")
    before = tour_json(fresh, "old", ".tours")
    assert run(fresh, "suggest-anchors", "--apply") == 0
    out = capsys.readouterr().out
    assert "learntour review old --step 1" in out and "summary: 1 anchored, 0 skipped" in out
    before["steps"][0]["anchor"] = {"symbol": "Router.dispatch"}
    assert tour_json(fresh, "old", ".tours") == before
    assert statuses(fresh)[("old", 1)] == "unreviewed"  # a maintainer still confirms the explanation
    run(fresh, "suggest-anchors", "--apply")
    assert "nothing to do" in capsys.readouterr().out


def test_suggest_anchors_uses_the_code_the_line_was_recorded_for(fresh, capsys):
    write_tour(fresh, {"file": "src/router.py", "line": 13})
    commit(fresh, "tour")
    moved = PY.replace("class Router:", "def new():\n    a = 1\n    b = 2\n    c = 3\n    d = 4\n    e = 5\n"
                       "    f = 6\n    g = 7\n    return a\n\nclass Router:")
    (fresh / "src" / "router.py").write_text(moved)
    commit(fresh, "code above the step")
    data = tour_json(fresh, "old", ".tours")  # an unrelated edit of the tour does not move the line
    data["title"] = "Renamed"
    (fresh / ".tours" / "old.tour").write_text(json.dumps(data, indent=2))
    commit(fresh, "title")
    git(fresh, "mv", ".tours/old.tour", ".tours/moved.tour")
    commit(fresh, "rename the tour")
    assert lt.enclosing_symbol(moved, 13, "a.py") == ("new", None)  # what the line says today
    run(fresh, "suggest-anchors")
    assert "Router.dispatch (lines 22-24; moved since line 13 was recorded)" in capsys.readouterr().out


def test_suggest_anchors_uses_the_commit_a_tour_is_tied_to(fresh, capsys):
    base = git(fresh, "rev-parse", "HEAD")
    (fresh / "src" / "router.py").write_text("\n" * 20 + PY)
    commit(fresh, "moved")
    write_tour(fresh, {"file": "src/router.py", "line": 13}, ref=base)
    commit(fresh, "tour")
    run(fresh, "suggest-anchors")
    assert "Router.dispatch (lines 32-34; moved" in capsys.readouterr().out


def test_suggest_anchors_uses_current_code_for_uncommitted_steps(fresh, capsys):
    (fresh / "src" / "router.py").write_text("\n" * 20 + PY)
    write_tour(fresh, {"file": "src/router.py", "line": 33})
    run(fresh, "suggest-anchors")
    assert "Router.dispatch (lines 32-34)" in capsys.readouterr().out


def test_suggest_anchors_reports_symbols_that_are_gone(fresh, capsys):
    write_tour(fresh, {"file": "src/router.py", "line": 13})
    commit(fresh, "tour")
    (fresh / "src" / "router.py").write_text(PY.replace("def dispatch", "def route"))
    commit(fresh, "rename")
    assert run(fresh, "suggest-anchors", "--apply") == 0
    assert "Router.dispatch, which line 13 was recorded for, no longer exists" in capsys.readouterr().out
    assert "anchor" not in tour_json(fresh, "old", ".tours")["steps"][0]


def test_suggest_anchors_new_overload_is_ambiguous(fresh, capsys):
    (fresh / "src" / "A.java").write_text("class A {\n  int f(int x) {\n    return x;\n  }\n}\n")
    write_tour(fresh, {"file": "src/A.java", "line": 3})
    commit(fresh, "tour")
    (fresh / "src" / "A.java").write_text(OVERLOADS)
    commit(fresh, "overload")
    run(fresh, "suggest-anchors")
    assert "A.f is declared more than once" in capsys.readouterr().out


def test_suggest_anchors_says_why_it_skips(fresh, capsys):
    (fresh / "notes.md").write_text("hi\n")
    write_tour(fresh, {"file": "src/router.py", "pattern": "def dispatch"}, {"file": "gone.py", "line": 1},
               {"file": "notes.md", "line": 1})
    commit(fresh, "tour")
    assert run(fresh, "suggest-anchors") == 0
    out = capsys.readouterr().out
    assert "no line number" in out and "file gone.py not found" in out and "symbols cannot be found in .md files" in out
    assert "--apply" not in out


def test_suggest_anchors_chosen_tour_and_steps(fresh, capsys):
    step = {"file": "src/router.py", "line": 13}
    write_tour(fresh, step, step, name="one")
    write_tour(fresh, step, name="two")
    commit(fresh, "tours")
    assert run(fresh, "suggest-anchors", "one", "--step", "2", "--apply") == 0
    assert [("anchor" in s) for s in tour_json(fresh, "one", ".tours")["steps"]] == [False, True]
    assert "anchor" not in tour_json(fresh, "two", ".tours")["steps"][0]
    capsys.readouterr()
    assert run(fresh, "suggest-anchors", "one", "--step", "3") == 1
    assert "no step 3" in capsys.readouterr().err
    assert run(fresh, "suggest-anchors", "nope") == 1
    assert "no tour 'nope'" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        run(fresh, "suggest-anchors", "--step", "1")


def test_suggest_anchors_warns_about_steps_that_share_a_symbol(fresh, capsys):
    write_tour(fresh, {"file": "src/router.py", "line": 13}, {"file": "src/router.py", "line": 14})
    commit(fresh, "tour")
    run(fresh, "suggest-anchors")
    assert "old.tour steps 1 and 2 share Router.dispatch" in capsys.readouterr().out


def test_suggest_anchors_in_a_package_of_a_larger_repository(fresh, capsys):
    package = fresh / "packages" / "api"
    (package / "src").mkdir(parents=True)
    (package / "src" / "router.py").write_text(PY)
    write_tour(package, {"file": "src/router.py", "line": 13})
    commit(fresh, "tour")
    (package / "src" / "router.py").write_text("\n" * 9 + PY)
    commit(fresh, "moved")
    run(package, "suggest-anchors")
    assert "Router.dispatch (lines 21-23; moved" in capsys.readouterr().out


def test_suggest_anchors_outside_git(tmp_path, capsys):
    (tmp_path / "a.py").write_text(PY)
    write_tour(tmp_path, {"file": "a.py", "line": 13})
    assert run(tmp_path, "suggest-anchors") == 0
    assert "Router.dispatch (lines 12-14)" in capsys.readouterr().out


# --------------------------------------------------------------------------
# list
# --------------------------------------------------------------------------
def listed_tour(repo, name, steps=(), title=None, **learning):
    folder = repo / ".learn" / "tours"
    folder.mkdir(parents=True, exist_ok=True)
    data = {**({"title": title} if title else {}), **({"learning": learning} if learning else {}), "steps": list(steps)}
    (folder / f"{name}.tour").write_text(json.dumps(data))


def listed_step(symbol=None, **fields):
    return {"file": "src/router.py", "description": "d", **({"anchor": {"symbol": symbol}} if symbol else {}), **fields}


@pytest.fixture
def listed(fresh, capsys):
    """Two tours, of which the first by file name needs the second."""
    listed_tour(fresh, "a-request",
                [listed_step("Router.dispatch"), listed_step("Router"), listed_step("gone"), listed_step(line=3)],
                "Life of a request", id="request", prerequisites=["overview"], level="intermediate",
                objectives=["Trace a request"])
    listed_tour(fresh, "overview", [listed_step("Router"), {"description": "Welcome"}], "Overview", level="beginner",
                objectives=["Name the parts", "Find the router"])
    run(fresh, "review", "overview")
    run(fresh, "review", "request", "--step", "1")
    capsys.readouterr()
    return fresh


def test_list_shows_tours_in_prerequisite_order(listed, capsys):
    assert run(listed, "list") == 0  # broken steps are for 'check' to fail on
    assert capsys.readouterr().out == """\
1. Overview (overview)
   beginner, 2 steps: all ok
   - Name the parts
   - Find the router

2. Life of a request (request)
   intermediate, 4 steps: 1 ok, 1 unanchored, 1 unreviewed, 1 broken
   take first: overview
   - Trace a request

2 tours, 6 steps: 3 ok, 1 unanchored, 1 unreviewed, 1 broken
next: learntour check
"""


def test_list_json(listed, capsys):
    assert run(listed, "list", "--format", "json") == 0
    first, second = json.loads(capsys.readouterr().out)
    assert first["id"] == "overview" and first["statuses"] == {"ok": 2}
    assert second == {"id": "request", "file": "a-request.tour", "title": "Life of a request",
                      "level": "intermediate", "objectives": ["Trace a request"], "prerequisites": ["overview"],
                      "steps": 4, "statuses": {"ok": 1, "unanchored": 1, "unreviewed": 1, "broken": 1}}


def test_list_changes_no_files(listed):
    def files():
        return {p: p.read_bytes() for p in listed.rglob("*") if p.is_file() and ".git" not in p.parts}
    before = files()
    run(listed, "list")
    assert files() == before


def test_list_plain_codetour_tour(fresh, capsys):
    listed_tour(fresh, "plain", [{"description": "Welcome"}], "Plain")
    listed_tour(fresh, "untitled")
    assert run(fresh, "list") == 0
    assert capsys.readouterr().out == """\
1. Plain (plain)
   1 step: all ok

2. untitled
   no steps yet

2 tours, 1 step: all ok
"""
    run(fresh, "list", "--format", "json")
    assert json.loads(capsys.readouterr().out)[1] == {
        "id": "untitled", "file": "untitled.tour", "title": None, "level": None, "objectives": [],
        "prerequisites": [], "steps": 0, "statuses": {}}


def test_list_unknown_prerequisite(fresh, capsys):
    listed_tour(fresh, "a", title="A", prerequisites=["setup", "b"])
    listed_tour(fresh, "b", title="B")
    assert run(fresh, "list") == 0
    assert "   take first: setup (not found), b\n" in capsys.readouterr().out


def test_list_prerequisite_cycle(fresh, capsys):
    listed_tour(fresh, "a", title="A", prerequisites=["b"])
    listed_tour(fresh, "b", title="B", prerequisites=["a"])
    for fmt in ("text", "json"):
        assert run(fresh, "list", "--format", fmt) == 0
        out, err = capsys.readouterr()
        assert out.index("A") < out.index("B")
        assert err == "warning: prerequisite cycle through 'a'; tours are listed by file name\n"


def test_list_shows_every_tour_when_ids_repeat(fresh, capsys):
    listed_tour(fresh, "a", title="A", id="same")
    listed_tour(fresh, "b", title="B", id="same")
    assert run(fresh, "list") == 0
    out = capsys.readouterr().out
    assert "1. A (same)" in out and "2. B (same)" in out


def test_list_without_tours(fresh, capsys):
    assert run(fresh, "list") == 1
    assert "learntour init" in capsys.readouterr().err


# --------------------------------------------------------------------------
# explain
# --------------------------------------------------------------------------
def test_explain_one_status(capsys):
    assert lt.main(["explain", "stale"]) == 0
    assert capsys.readouterr().out == """\
stale: the code this step explains changed after the step was last reviewed.

The explanation may still be right. Most changed code still matches its
explanation, so treat this as a prompt to re-read, not as an error.

What to do:
  1. Read the step next to the current code.
  2. Update the explanation in the tour file if it no longer fits.
  3. Record the review: learntour review TOUR --step N

In check: a warning. Fails with --strict.
"""


def test_explain_covers_every_status_from_least_to_most_serious(capsys):
    assert lt.main(["explain"]) == 0
    out = capsys.readouterr().out
    assert [line.split()[0] for line in out.split("\n\n")[0].splitlines()] == list(lt.SEVERITY)
    assert out.endswith("\nnext: learntour explain STATUS\n")
    for status in lt.SEVERITY:
        assert lt.main(["explain", status]) == 0
        out = capsys.readouterr().out
        assert out.startswith(f"{status}: ") and "\nWhat to do:" in out and "\nIn check: " in out


@pytest.mark.parametrize("status", lt.SEVERITY)
def test_explain_says_what_check_does(status, monkeypatch, repo, capsys):
    r, _ = repo
    monkeypatch.setattr("learntour.cli.check_tours", lambda *_: [
        {"tour": "t.tour", "step": 1, "file": "", "line": None, "status": status, "message": ""}])
    fails, fails_strict = run(r, "check") == 1, run(r, "check", "--strict") == 1
    capsys.readouterr()
    run(r, "check", "--format", "github")
    warns = capsys.readouterr().out.startswith("::warning")
    lt.main(["explain", status])
    effect = capsys.readouterr().out.split("In check: ")[1]
    assert effect.startswith("fails.") == fails
    assert ("--strict" in effect) == (fails_strict and not fails)
    assert effect.startswith("a warning.") == warns


def test_explain_works_outside_a_repository(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("learntour.cli.find_root", lambda: pytest.fail("looked for a repository"))
    assert lt.main(["explain", "broken"]) == 0


def test_explain_unknown_status(capsys):
    with pytest.raises(SystemExit) as exc:
        lt.main(["explain", "rotten"])
    assert exc.value.code == 2 and "unreviewed" in capsys.readouterr().err


# --------------------------------------------------------------------------
# Ways to run it
# --------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parents[1]


def python(*args, cwd, **env):
    return subprocess.run([sys.executable, *map(str, args)], cwd=cwd, env={**os.environ, **env},
                          capture_output=True, text=True)


def test_single_file_bundle_checks_a_repository(repo, tmp_path):
    r, _ = repo
    pyz = tmp_path / "learntour.pyz"
    built = python(ROOT / "tools" / "build_pyz.py", pyz, cwd=tmp_path)
    assert built.returncode == 0, built.stderr
    with zipfile.ZipFile(pyz) as z:
        modules = {p.name for p in (ROOT / "src" / "learntour").glob("*.py")}
        assert {n for n in z.namelist() if not n.endswith("/")} == {"__main__.py", *(f"learntour/{m}" for m in modules)}
    assert python(pyz, "--version", cwd=r).stdout.strip() == lt.VERSION
    run(r, "review", "lifecycle")
    result = python(pyz, "check", cwd=r)
    assert result.returncode == 0, result.stderr
    assert "summary: " in result.stdout


def test_python_m_learntour(tmp_path):
    result = python("-m", "learntour", "--version", cwd=tmp_path, PYTHONPATH=str(ROOT / "src"))
    assert result.stdout.strip() == lt.VERSION, result.stderr


def test_modules_do_not_depend_on_import_order(tmp_path):
    for module in sorted(p.stem for p in (ROOT / "src" / "learntour").glob("[a-z]*.py")):
        result = python("-c", f"import learntour.{module}", cwd=tmp_path, PYTHONPATH=str(ROOT / "src"))
        assert result.returncode == 0, result.stderr


# --------------------------------------------------------------------------
# Pre-commit hook
# --------------------------------------------------------------------------
@pytest.fixture
def hooked(fresh, monkeypatch):
    """A repository with a reviewed tour that runs the hook of .pre-commit-hooks.yaml before each commit."""
    (fresh / "src" / "router.py").write_text("def route():\n    return 1\n\n\ndef serve():\n    return 2\n")
    commit(fresh, "code")
    assert run(fresh, "new", "Overview") == 0
    for symbol in ("route", "serve"):
        assert run(fresh, "add", "overview", str(fresh / "src" / "router.py"), symbol, "Explained") == 0
    commit(fresh, "tour")
    entry = re.search(r"^  entry: learntour (.+)$", (ROOT / ".pre-commit-hooks.yaml").read_text(), re.M).group(1)
    hook = fresh / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f'#!/bin/sh\nexec "{sys.executable}" -m learntour {entry}\n')
    hook.chmod(0o755)
    monkeypatch.setenv("PYTHONPATH", str(ROOT / "src"))
    return fresh


def try_commit(repo, old, new):
    path = repo / "src" / "router.py"
    path.write_text(path.read_text().replace(old, new))
    return subprocess.run(["git", "-C", str(repo), "commit", "-qam", "change"], capture_output=True, text=True)


def test_hook_stops_a_commit_that_breaks_a_step(hooked):
    result = try_commit(hooked, "def serve", "def start")
    assert result.returncode == 1
    assert "broken" in result.stdout + result.stderr and "serve not found" in result.stdout + result.stderr
    tour = hooked / ".learn" / "tours" / "overview.tour"  # fixing the tour in the same commit is enough
    tour.write_text(tour.read_text().replace('"serve"', '"start"'))
    assert try_commit(hooked, "", "").returncode == 0


def test_hook_lets_stale_steps_through(hooked):
    # 'review' compares with the last commit, so a step cannot be reviewed before its change is committed.
    result = try_commit(hooked, "return 1", "return 10")
    assert result.returncode == 0, result.stderr
    assert "stale" in result.stdout + result.stderr


def test_hook_in_a_linked_worktree(hooked, tmp_path):
    git(hooked, "worktree", "add", "-q", str(tmp_path / "linked"))
    assert try_commit(tmp_path / "linked", "return 1", "return 10").returncode == 0
    assert try_commit(tmp_path / "linked", "def serve", "def start").returncode == 1


def test_hook_runs_whatever_files_change():
    text = (ROOT / ".pre-commit-hooks.yaml").read_text()
    assert "\n  always_run: true\n" in text and "\n  pass_filenames: false\n" in text


# --------------------------------------------------------------------------
# GitHub Action
# --------------------------------------------------------------------------
def action(cwd, tours="", strict="false", repo=""):
    """Run the action's script as action.yml does. Its paths are relative to the workspace."""
    env = {**os.environ, "LEARNTOUR_PYTHON": sys.executable, "TOURS": tours, "STRICT": strict, "REPO": repo}
    return subprocess.run(["bash", str(ROOT / "tools" / "action.sh")], cwd=cwd, env=env, capture_output=True, text=True)


needs_safe_path = pytest.mark.skipif(sys.version_info < (3, 11), reason="the action runs Python 3.12 and uses -P")


@needs_safe_path
def test_action_passes_and_fails_like_check(fresh):
    listed_tour(fresh, "a", [listed_step("Router")], "A", objectives=["x"])
    result = action(fresh)
    assert result.returncode == 0 and "::warning file=src/router.py" in result.stdout
    assert action(fresh, strict="true").returncode == 1  # never reviewed
    run(fresh, "review", "a")
    assert action(fresh, strict="true").returncode == 0
    listed_tour(fresh, "a", [listed_step("gone")], "A", objectives=["x"])
    assert action(fresh).returncode == 1


@needs_safe_path
def test_action_reports_broken_steps_when_validate_fails(fresh):
    listed_tour(fresh, "a", [listed_step("gone")], "A", objectives=["x"], prerequisites=["nope"])
    result = action(fresh)
    assert result.returncode == 1
    assert "unknown prerequisite 'nope'" in result.stdout and "::error file=" in result.stdout
    listed_tour(fresh, "a", [listed_step("Router")], "A", objectives=["x"], prerequisites=["nope"])
    assert action(fresh).returncode == 1  # 'check' alone would pass


@needs_safe_path
def test_action_repo_and_tours(fresh):
    listed_tour(fresh / "src", "a", [{"file": "router.py", "description": "d", "anchor": {"symbol": "gone"}}], "A")
    (fresh / "src" / ".learn" / "tours").rename(fresh / "src" / "my tours")
    result = action(fresh, repo="src", tours="my tours")
    assert result.returncode == 1 and "gone not found in router.py" in result.stdout
    assert "::error file=src/router.py" in result.stdout or "::error file=src/my tours/a.tour" in result.stdout


@needs_safe_path
def test_action_ignores_modules_in_the_repository(fresh):
    listed_tour(fresh, "a", [listed_step("Router")], "A")
    for name in ("json.py", "learntour.py"):
        (fresh / name).write_text("raise SystemExit('imported from the repository')")
    assert action(fresh).returncode == 0


@pytest.mark.parametrize("strict", ["yes", "True", ""])
def test_action_rejects_other_values_of_strict(fresh, strict):
    result = action(fresh, strict=strict)
    assert result.returncode == 2
    assert result.stdout == f"::error title=LearnTour::strict must be true or false, not '{strict}'\n"


def test_action_passes_every_input_to_the_script():
    text = (ROOT / "action.yml").read_text()
    inputs = re.findall(r"^  (\w+):$", text.split("\ninputs:\n")[1].split("\nruns:")[0], re.M)
    assert inputs == ["tours", "strict", "repo"]
    for name in inputs:
        assert f"{name.upper()}: ${{{{ inputs.{name} }}}}\n" in text
    assert "update-environment: false" in text  # later steps keep their own Python


def test_action_tag_moves_to_the_newest_release_only(fresh, tmp_path):
    def move(tag):
        return subprocess.run(["bash", str(ROOT / "tools" / "move_action_tag.sh"), tag], cwd=fresh,
                              capture_output=True, text=True)

    def remote(ref):
        return git(tmp_path / "remote", "rev-parse", ref + "^{commit}")

    git(tmp_path, "init", "-q", "--bare", "remote")
    git(fresh, "remote", "add", "origin", str(tmp_path / "remote"))
    for tag in ("v0.9.0", "v0.10.0", "v0.9.1", "v1.0.0"):  # v0.9.1 is a fix for an older version
        (fresh / "note").write_text(tag)
        commit(fresh, tag)
        git(fresh, "tag", tag)
        git(fresh, "push", "-q", "origin", tag)
        result = move(tag)
        assert result.returncode == 0, result.stderr
    assert remote("v0") == remote("v0.10.0")
    assert remote("v1") == remote("v1.0.0")
    assert move("v0.10").returncode == 2
