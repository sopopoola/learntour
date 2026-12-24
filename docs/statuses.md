# Statuses

`learntour check` gives every step one of these statuses. `learntour explain STATUS` says
the same in the terminal, and `learntour list` counts them for each tour.

| Status | Meaning | `check` |
|---|---|---|
| [`ok`](#ok) | The code is unchanged since the step was reviewed | passes |
| [`drift`](#drift) | The code moved, so the step's line number is out of date | passes, with a notice |
| [`unanchored`](#unanchored) | The step has only a line number, so changes to its code go unnoticed | passes, with a warning |
| [`unreviewed`](#unreviewed) | Nobody has confirmed that the step matches the code | passes, with a warning; fails with `--strict` |
| [`stale`](#stale) | The code changed after the step was last reviewed | passes, with a warning; fails with `--strict` |
| [`broken`](#broken) | The file or symbol no longer exists | fails |

## `ok`

There is nothing to do. Changes to spacing and indentation do not count as changes. Steps
without a file are always `ok`, because there is no code to compare them with.

## `drift`

The explanation still holds, but CodeTour may open the step at the wrong line. Run
`learntour sync`, which updates the line numbers of all tours.

## `unanchored`

Run `learntour suggest-anchors` to see which symbol the line belongs to, and add `--apply` to
use it. Or write the anchor in the tour file yourself. See
[Upgrade CodeTour tours](recipes/upgrade-codetour.md).

## `unreviewed`

Either the step was never reviewed, or its symbol cannot be found at the commit it was
reviewed at. Read the step next to the code, then run `learntour review`.

If this happens only in CI, the checkout probably lacks older commits. Use
`fetch-depth: 0`, as in [Keep tours current](recipes/keep-current.md#on-github).

## `stale`

Re-read the step. It may still be right: in our [evaluation](evaluation.md), most changed code
still matched its explanation. Update the step if needed, commit the code, then run
`learntour review`.

## `broken`

The code was renamed, moved, or removed, or the step's line number is past the end of the
file. If git detects that the file was renamed, the message names the new one. Correct the
`file` or `symbol` in the tour file, or rewrite or delete the step. Then run
`learntour review`.

## What the check can and cannot tell

No step outlives a change to the code it is anchored to without being flagged. But `check`
cannot tell whether an explanation is right, and it does not notice changes elsewhere in the
code that make an explanation wrong.
