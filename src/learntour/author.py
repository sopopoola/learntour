"""Create tours and steps, and set up a repository. Prompts appear only in a terminal."""
import json
import os
import re
import sys
from pathlib import Path

from . import VERSION
from .check import fingerprint, mark_reviewed
from .git import Reader
from .symbols import LANG_BY_EXT, resolve
from .tours import LEVELS, UserError, default_tours, find_tour, save_tour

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
      - run: pip install "learntour@VERSION@"
      - run: learntour@OPTIONS@ validate
      - run: learntour@OPTIONS@ check --format github
"""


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


def ci_workflow(options=""):
    major, minor, patch = (int(n) for n in VERSION.split(".")[:3])
    if ".dev" in VERSION and patch == 0:
        minor -= 1  # this minor version is not on PyPI yet, so install the one before
    release = f"=={major}.{minor}.*" if minor >= 0 else f"<{major}"
    return CI_WORKFLOW.replace("@VERSION@", release).replace("@OPTIONS@", options)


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
