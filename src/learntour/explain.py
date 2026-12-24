"""What each status of `check` means, and what to do about it."""

# status: (one line, sentence, background, what to do, effect on `check`), from least to most serious
STATUSES = {
    "ok": (
        "the code is unchanged since the step was reviewed",
        "the code this step explains is unchanged since the step was reviewed.",
        "Changes to spacing and indentation do not count. Steps without a file are\n"
        "always ok, because there is no code to compare them with.",
        ["Nothing."],
        "nothing is reported."),
    "drift": (
        "the code moved, so the step's line number is out of date",
        "the code this step explains is unchanged, but it moved to another line.",
        "The explanation still holds. Only CodeTour's line number is out of date, so\n"
        "the tour may open at the wrong place.",
        ["Update the line numbers of all tours: learntour sync"],
        "a notice. Never fails."),
    "unanchored": (
        "the step has only a line number, so changes to its code go unnoticed",
        "this step is tied to a line number, not to a symbol.",
        "Line numbers go wrong when code moves, and a change to the code cannot be\n"
        "noticed. An anchor names the function, class, or other symbol instead.",
        ["See which symbol the line belongs to: learntour suggest-anchors",
         "Add the proposed anchors: learntour suggest-anchors --apply\n"
         "Or write one in the tour file: \"anchor\": {\"symbol\": \"Router.dispatch\"}",
         "Check that the explanation fits the symbol, then record the review:\n"
         "learntour review TOUR --step N"],
        "a warning. Never fails."),
    "unreviewed": (
        "nobody has confirmed that the step matches the code",
        "nobody has confirmed that this step matches the code.",
        "Either the step was never reviewed, or its symbol cannot be found at the\n"
        "commit it was reviewed at. In CI, that commit may be missing because the\n"
        "checkout does not fetch the full history.",
        ["Read the step next to the current code.",
         "Update the explanation in the tour file if it does not fit.",
         "Record the review: learntour review TOUR --step N"],
        "a warning. Fails with --strict."),
    "stale": (
        "the code changed after the step was last reviewed",
        "the code this step explains changed after the step was last reviewed.",
        "The explanation may still be right. Most changed code still matches its\n"
        "explanation, so treat this as a prompt to re-read, not as an error.",
        ["Read the step next to the current code.",
         "Update the explanation in the tour file if it no longer fits.",
         "Record the review: learntour review TOUR --step N"],
        "a warning. Fails with --strict."),
    "broken": (
        "the file or symbol no longer exists",
        "the file or symbol this step explains no longer exists.",
        "It was renamed, moved, or removed, or the step's line number is past the end\n"
        "of the file. A learner who takes the tour now gets lost here.",
        ["If the code was renamed or moved, correct \"file\" or the anchor's \"symbol\" in\n"
         "the tour file. If it is gone, rewrite the step or remove it.",
         "Check that the explanation fits the code.",
         "Record the review: learntour review TOUR --step N"],
        "fails."),
}


def explain_status(status=None):
    """Print what `status` means and what to do about it, or one line about each status."""
    if status is None:
        for name, (short, *_) in STATUSES.items():
            print(f"{name:<10}  {short}")
        print("\nnext: learntour explain STATUS")
        return
    _, sentence, background, actions, effect = STATUSES[status]
    print(f"{status}: {sentence}\n\n{background}\n\nWhat to do:")
    for n, action in enumerate(actions, start=1):
        number = f"{n}. " if len(actions) > 1 else ""
        print(f"  {number}" + action.replace("\n", "\n  " + " " * len(number)))
    print(f"\nIn check: {effect}")
