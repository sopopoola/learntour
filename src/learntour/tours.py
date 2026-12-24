"""Tour files: load, save, order, validate, and render them for a learner."""
import json
from pathlib import Path

from .symbols import resolve

LEVELS = ("beginner", "intermediate", "advanced")
FADE_PROMPT = ("*Before reading on, explain to yourself what this code does and why. "
               "You have passed enough checkpoints to try this one unaided.*")


class UserError(Exception):
    """A problem the user can fix; the command stops before writing anything."""


def default_tours(root):
    """.learn/tours, unless the repository only has CodeTour's .tours."""
    root = Path(root)
    return ".tours" if (root / ".tours").is_dir() and not (root / ".learn" / "tours").is_dir() else ".learn/tours"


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
