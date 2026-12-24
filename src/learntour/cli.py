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
  list       show tours in prerequisite order, with objectives and status counts
  validate   check tour structure, prerequisites, and reviewed commits
  check      compare every step with the code; for CI (exit 1 on broken steps)
  explain    say what a status of check means and what to do about it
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
import json
import sys
from pathlib import Path

from . import VERSION
from .author import add_step, init, new_tour
from .check import check_tours, list_tours, mark_reviewed, replay, report
from .explain import STATUSES, explain_status
from .git import Git, Reader, find_root
from .suggest import suggest_anchors
from .symbols import resolve
from .tours import LEVELS, UserError, default_tours, find_tour, load_tours, render, save_tour, validate


def fail(message):
    print(f"error: {message}", file=sys.stderr)
    return 1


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
    ls = sub.add_parser("list", help="show tours in the order to take them", description="Show each tour with its "
                        "level, objectives, prerequisites, and how many steps have each status. Changes nothing, and "
                        "does not fail when steps are broken; 'check' does.")
    ls.add_argument("--format", choices=["text", "json"], default="text")
    sub.add_parser("validate", help="check tour structure")
    c = sub.add_parser("check", help="compare steps with the code (for CI)")
    c.add_argument("--format", choices=["text", "text-all", "github", "json"], default="text")
    c.add_argument("--strict", action="store_true", help="also fail on stale or unreviewed steps")
    ex = sub.add_parser("explain", help="say what a status means and what to do about it",
                        description="Say what a status that 'check' reports means, and what to do about it. "
                        "Without a status, list them all.")
    ex.add_argument("status", nargs="?", choices=STATUSES, metavar="STATUS", help=", ".join(STATUSES))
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

    if args.cmd == "explain":  # needs no repository
        explain_status(args.status)
        return 0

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

    if args.cmd == "list":
        list_tours(tours, check_tours(tours, Reader(git), git), args.format)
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
