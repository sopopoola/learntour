"""Compare the steps of tours with the code, now or over history, and list tours with the results."""
import csv
import difflib
import hashlib
import json
import re
import sys

from .git import Reader
from .symbols import resolve
from .tours import ordered

SEVERITY = {"ok": 0, "drift": 1, "unanchored": 2, "unreviewed": 2, "stale": 3, "broken": 4}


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


def count_statuses(results):
    """How many steps have each status, leaving out statuses that no step has."""
    counts = {s: sum(r["status"] == s for r in results) for s in SEVERITY}
    return {s: n for s, n in counts.items() if n}


def overview(tours, results):
    """What `list` shows about each tour, in prerequisite order, or by file name if there is a cycle."""
    try:
        seq = ordered(tours)
        seq += [t for t in tours if not any(t is s for s in seq)]  # `ordered` keeps one tour per id
    except ValueError as exc:
        print(f"warning: {exc}; tours are listed by file name", file=sys.stderr)
        seq = tours
    entries = []
    for t in seq:
        learning, steps = t["data"].get("learning", {}), [r for r in results if r["tour"] == t["path"].name]
        entries.append({"id": t["id"], "file": t["path"].name, "title": t["data"].get("title") or None,
                        "level": learning.get("level"), "objectives": learning.get("objectives", []),
                        "prerequisites": learning.get("prerequisites", []), "steps": len(steps),
                        "statuses": count_statuses(steps)})
    return entries


def list_tours(tours, results, fmt="text"):
    """Print a table of contents of the tours. `results` are those of `check_tours`."""
    entries = overview(tours, results)
    if fmt == "json":
        print(json.dumps(entries, indent=2, ensure_ascii=False))
        return

    def steps(count, statuses):
        if not count:
            return "no steps yet"
        summary = "all ok" if set(statuses) == {"ok"} else ", ".join(f"{n} {s}" for s, n in statuses.items())
        return f"{count} step{'s' * (count != 1)}: {summary}"

    ids = {e["id"] for e in entries}
    for n, e in enumerate(entries, start=1):
        print(f"{n}. {e['title']} ({e['id']})" if e["title"] else f"{n}. {e['id']}")
        print("   " + (f"{e['level']}, " if e["level"] else "") + steps(e["steps"], e["statuses"]))
        if e["prerequisites"]:
            print("   take first: " + ", ".join(p if p in ids else f"{p} (not found)" for p in e["prerequisites"]))
        for objective in e["objectives"]:
            print(f"   - {objective}")
        print()
    total = count_statuses(results)
    print(f"{len(entries)} tour{'s' * (len(entries) != 1)}, {steps(len(results), total)}")
    if set(total) - {"ok"}:
        print("next: learntour check")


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
