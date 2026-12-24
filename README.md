# LearnTour

**Code tours that newcomers can learn from, checked against the code like tests.**

A code tour walks a newcomer through a codebase one step at a time: *start
here, this is where a request comes in, this is why it is built this way.*
Tours are valuable, and they rot: the code moves on and the tour quietly starts
explaining code that no longer exists.

LearnTour fixes both halves of that:

- **Learning design.** Each tour states what the learner will be able to do, which
  tours to take first, and its level. Steps can carry a checkpoint question, and an
  explanation can fade once a learner has shown they no longer need it.
- **Kept in step with the code.** Each step is anchored to a code symbol
  (`Router.dispatch`) rather than a line number. A check in CI fails the pull
  request when a step's code disappears, and warns when the code it explains has
  changed since a maintainer last reviewed the step.

LearnTour tours are ordinary [CodeTour](https://github.com/microsoft/codetour)
files with a few extra fields, so the CodeTour extension for VS Code can still
record and play them.

```
$ learntour check
stale      request-lifecycle.tour step 1   Router.dispatch changed since 6a6e8a10a17d (+1/-1 lines); update the explanation if needed, then re-review
broken     request-lifecycle.tour step 2   symbol health not found in src/server/router.py
summary: 1 stale, 1 broken (2 steps)
```

## Install

LearnTour needs Python 3.9+ and git, and nothing else.

```
pip install learntour
```

For the development version, use
`pip install git+https://github.com/sopopoola/learntour`.

Or use the single-file version: from 0.2.0, each
[release](https://github.com/sopopoola/learntour/releases) includes
`learntour.pyz`. Put it in your repository (for example in `tools/`) and run it
with `python tools/learntour.pyz`. To build it from a clone of this repository,
run `python tools/build_pyz.py`.

## Write your first tour

1. **Set up the repository.**

   ```
   learntour init
   ```

   This creates a starter tour in `.learn/tours/`, a CI workflow for GitHub, and
   the VS Code setting that lets CodeTour find the folder. It never overwrites a
   file. If you already have CodeTour tours in `.tours/`, they stay there, and
   `init` offers to add learning metadata to them.

2. **Add steps.** Name the file, the symbol to explain, and the explanation:

   ```
   learntour add overview src/server/router.py Router.dispatch "Every request enters here. It looks up the handler for the path and calls it." --checkpoint "Which handler serves /health?"
   ```

   LearnTour finds the line, and records the current commit as the one at which
   the explanation matches the code. Commit the code first: a step for
   uncommitted code is added, but not marked as reviewed.

3. **Create more tours.** `new` asks for the objectives, the level, and the tours
   to take first:

   ```
   learntour new "How a request is handled"
   ```

4. **Check the tours, then commit them.**

   ```
   learntour validate      # structure, prerequisites, reviewed commits
   learntour check         # every step against the code
   learntour list          # the tours, in the order to take them
   ```

You can also record tours with the CodeTour extension or write the JSON
([docs/format.md](https://github.com/sopopoola/learntour/blob/main/docs/format.md)). Then add an `anchor` to each step, run
`learntour sync` to fill in the line numbers, and run `learntour review TOUR`.

### Upgrade existing CodeTour tours

Steps recorded with CodeTour have only a line number, so LearnTour cannot tell
when their code changes. `suggest-anchors` finds the symbol each one explains:

```
$ learntour suggest-anchors
propose   request.tour step 1   src/server/router.py:12  Router.dispatch (lines 12-14)
propose   request.tour step 2   src/server/router.py:30  Router.add (lines 41-44; moved since line 30 was recorded)
skip      request.tour step 3   src/app.ts:14  not inside a named symbol
summary: 2 proposed, 1 skipped
next: learntour suggest-anchors --apply
```

It looks at the code as it was when the line number was recorded, so it also works
for tours whose line numbers are out of date. When it is not sure, it skips the
step and says why. `--apply` adds the anchors and changes nothing else. The steps
are then `unreviewed`: read each explanation, and record it with
`learntour review`.

### What a tour looks like

```json
{
  "$schema": "https://aka.ms/codetour-schema",
  "title": "How a request is handled",
  "learning": {
    "id": "how-a-request-is-handled",
    "objectives": ["Trace one request from the router to its handler"],
    "prerequisites": ["overview"],
    "level": "beginner"
  },
  "steps": [
    {
      "file": "src/server/router.py",
      "line": 12,
      "description": "Every request enters here. It looks up the handler for the path and calls it.",
      "anchor": { "symbol": "Router.dispatch" },
      "checkpoint": "Which handler serves /health?",
      "reviewed": "6a6e8a10a17d",
      "fingerprint": "5ee67b84c1f02f0e76f9c7ee0fb7b5b06ae0d1d1"
    }
  ]
}
```

### In CI

`init` creates the workflow in
[examples/ci/learntour.yml](https://github.com/sopopoola/learntour/blob/main/examples/ci/learntour.yml). You can use the action
in a workflow of your own instead:

```yaml
- uses: actions/checkout@v7
  with: { fetch-depth: 0 }   # the commits that steps were reviewed at must be available
- uses: sopopoola/learntour@v0
  with:
    strict: true
```

| Input | Default | What it does |
|---|---|---|
| `tours` | `.learn/tours` if it exists, else `.tours` | Tour folder |
| `strict` | `false` | Also fail on `stale` or `unreviewed` steps |
| `repo` | the top of the repository | Folder of a package inside a larger repository |

The action runs `validate` and `check`, and fails if either does. `v0` is the newest
0.x release, starting with 0.2.0. For a version that never changes, name it in full,
for example `@v0.2.0`.

When a pull request changes code that a step explains, its author sees a
warning on the changed lines. They update the explanation if needed, then run
`learntour review <tour> --step N` to record that it is current.

### Before each commit

A hook can stop a commit that breaks a step, for example by renaming a function
that a tour explains. With the [pre-commit](https://pre-commit.com) tool, add this
to `.pre-commit-config.yaml`, then run `pre-commit install`:

```yaml
repos:
  - repo: https://github.com/sopopoola/learntour
    rev: v0.2.0   # the first version with this hook
    hooks:
      - id: learntour
```

The tool shows the output of a hook only when it fails. To see warnings about
`stale` steps too, add `verbose: true` below the `id`.

Without the tool, put this in `.git/hooks/pre-commit` and make the file executable:

```sh
#!/bin/sh
exec learntour check
```

This version checks the files in your folder, including changes you have not staged.

Do not add `--strict` in a hook. `review` compares a step with the last commit, so a
step whose code you are changing stays `stale` until you commit, and `--strict`
would stop that commit. Commit first, then review.

## What the check reports

| Status | Meaning | Fails `check`? |
|---|---|---|
| `ok` | The anchored code is unchanged since review | no |
| `drift` | The code moved; run `sync` to update line numbers | no |
| `stale` | The anchored code changed since review: re-read the step | warning (fails with `--strict`) |
| `unreviewed` | The step has never been reviewed | warning (fails with `--strict`) |
| `unanchored` | The step uses only a line number; add an anchor, for example with `suggest-anchors` | warning |
| `broken` | The file or symbol no longer exists | **yes** |

A `stale` warning means *re-read this step*, not *this step is wrong*: in our
evaluation most changed code still matched its explanation
([docs/evaluation.md](https://github.com/sopopoola/learntour/blob/main/docs/evaluation.md)). A `broken` step always needs a
fix. `learntour explain STATUS` says what to do about each status.

## Commands

| Command | What it does |
|---|---|
| `init [--yes] [--no-ci]` | Sets up a repository: starter tour, CI workflow, VS Code setting. `--yes` adds learning metadata to existing CodeTour tours without asking |
| `new TITLE [--id ID] [--objective TEXT] [--level LEVEL] [--prerequisite ID]` | Creates a tour without steps. In a terminal, it asks for what you leave out. `--objective` and `--prerequisite` can be repeated |
| `add TOUR FILE SYMBOL [EXPLANATION]` | Adds a step for a symbol and marks it as reviewed at the current commit. `-` reads the explanation from stdin |
| `list [--format text\|json]` | Shows tours in prerequisite order with their level, objectives, and how many steps have each status. Always exits 0 when there are tours; use `check` to fail a build |
| `validate` | Checks structure, prerequisites (including cycles), and that `reviewed` commits exist |
| `check [--strict] [--format text\|github\|json]` | Compares every step with the code. `github` prints only workflow annotations |
| `explain [STATUS]` | Says what a status that `check` reports means and what to do about it. Without a status, lists them all |
| `suggest-anchors [TOUR] [--step N] [--apply]` | Proposes a symbol anchor for each step that has only a line number. Changes nothing without `--apply` |
| `sync` | Updates CodeTour `line` fields from anchors |
| `review TOUR [--step N] [--at REV]` | Records that steps were reviewed |
| `render --passed N` | Writes plain CodeTour files for a learner who has passed N checkpoints: faded explanations, checkpoints shown, tours chained in prerequisite order |
| `replay --from REV [--to REV]` | Replays `check` over a range of commits, to see how a tour would have aged |

`add` also takes `--checkpoint QUESTION`, `--answer TEXT`, `--fade N`,
`--position N` (insert instead of append), and `--unreviewed`. Use `--unreviewed`
when a script or an AI model wrote the explanation, so that a maintainer still
has to confirm it. If the code has uncommitted changes, `add` leaves the step
unreviewed and tells you what to run after committing.

Global options, given before the command: `--repo PATH` (default: the git
repository you are in) and `--tours DIR`.

## Languages

| Language | How symbols are found |
|---|---|
| Python | The `ast` module: functions, classes, methods (`Router.dispatch`) |
| JavaScript / TypeScript | Declaration patterns plus brace matching |
| Java | Declaration patterns plus brace matching (`Class.method`) |
| Go | Declaration patterns; `Type.Method` matches a method with that receiver |
| Rust | Declaration patterns; `Type.method` matches a function in an `impl Type` block |

Outside Python, unusual declarations (for example, macro-generated symbols) may
not resolve; such steps are reported as `broken` rather than silently ignored.
Better parsing is on the [roadmap](https://github.com/sopopoola/learntour/blob/main/ROADMAP.md).

## Examples

[examples/](https://github.com/sopopoola/learntour/tree/main/examples/) has tours for three real projects (pip, zola,
cert-manager) and the result of replaying the check over a year of their
history. [docs/evaluation.md](https://github.com/sopopoola/learntour/blob/main/docs/evaluation.md) explains how to reproduce it.

## Contributing

Contributions are welcome, especially support for more languages and the items
in [ROADMAP.md](https://github.com/sopopoola/learntour/blob/main/ROADMAP.md). See [CONTRIBUTING.md](https://github.com/sopopoola/learntour/blob/main/CONTRIBUTING.md).

## License

[MIT](https://github.com/sopopoola/learntour/blob/main/LICENSE)
