"""Propose symbol anchors for steps that have only a line number."""
import json

from .git import Reader
from .symbols import declared, enclosing_symbol, resolve
from .tours import save_tour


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
