# How tours age: a year of three projects

We wrote two tours each for three open-source projects, reviewed them at the
last commit before 1 October 2025, and replayed `learntour check` over every
first-parent commit up to late September 2026. The tours and results are in
[`examples/`](https://github.com/sopopoola/learntour/tree/main/examples).

## How often the check fires

| Repository | Language | Commits | Steps | Flagged | Broken | Commits that raised a flag |
|---|---|---|---|---|---|---|
| pypa/pip | Python | 300 | 10 | 8 | 0 | 5 (1.7%) |
| getzola/zola | Rust | 159 | 11 | 10 | 2 | 2 (1.3%) |
| cert-manager/cert-manager | Go | 681 | 10 | 6 | 0 | 6 (0.9%) |
| **Total** | | **1,140** | **31** | **24 of 31 (77%)** | **2** | **13 (1.1%)** |

Most steps were flagged at some point in the year, but flags came from few
commits: 13 of 1,140 raised one, so a maintainer sees a warning on about one
pull request in a hundred. Each replay took under 30 seconds.

## Were the flags right?

For each of the 24 flagged steps, we compared the explanation with the code
change, both when the step was first flagged and at the end of the year
([`examples/flag_judgments.csv`](https://github.com/sopopoola/learntour/blob/main/examples/flag_judgments.csv), judged by one
author).

| Signal | Steps | Explanation had to be rewritten |
|---|---|---|
| `broken` (the function was removed) | 2 | 2 |
| `stale` (the function changed) | 23 | 1 when flagged; 2 more explanations became incomplete |
| **Any flag** | **24** | **3 over the year**, all in zola |

One zola step was flagged `stale` in January, when its explanation still held,
and `broken` in August, when a refactoring removed its function.

What this means for users:

- **`broken` is reliable.** Both broken steps needed rewriting.
- **`stale` is a prompt to re-read, not a verdict.** Most changed functions still
  matched their one-sentence explanations. Removing 37 lines from a pip
  function left its explanation correct, while a similar change in zola (rendering
  moved out of `Site.build`) made one wrong, so the size of a change does not
  predict whether it matters.
- **Longer explanations will go stale more often.** Ours were one sentence each,
  which makes them hard to break.
- **Changes outside an anchor are not seen.** An explanation can become wrong
  because code it calls changed; the check cannot detect that.

## Reproduce a replay

| Repository | Reviewed at | Replayed to |
|---|---|---|
| pip | `ed055186f3a4` | `a7002c9771a6` |
| zola | `50bf331244a3` | `42c89b672144` |
| cert-manager | `3ecbe297f0d1` | `def0e82d4f2b` |

```
git clone https://github.com/getzola/zola && cd zola
cp -r path/to/learntour/examples/zola/.tours .
learntour replay --from 50bf331244a3 --to 42c89b672144
```

`replay` writes `replay.csv`, with one row each time a step's status changes,
and prints a summary.
