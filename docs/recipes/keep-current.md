# Keep tours current

A tour is only useful while it matches the code. `learntour check` compares the two; this
page shows how to run it without thinking about it, and what to do when it reports
something.

## On GitHub

`learntour init` creates a
[workflow](https://github.com/sopopoola/learntour/blob/main/examples/ci/learntour.yml) that
checks the tours on every pull request. In a workflow of your own, use the action instead:

```yaml
- uses: actions/checkout@v7
  with: { fetch-depth: 0 }   # the commits that steps were reviewed at must be available
- uses: sopopoola/learntour@v0
```

| Input | Default | What it does |
|---|---|---|
| `tours` | `.learn/tours` if it exists, else `.tours` | Tour folder |
| `strict` | `false` | Also fail on `stale` or `unreviewed` steps |
| `repo` | the top of the repository | Folder of a package inside a larger repository |

The action runs `validate` and `check`, and fails if either does. `v0` is the newest 0.x
release, starting with 0.2.0. For a version that never changes, name it in full, for
example `@v0.2.0`.

When a pull request changes code that a step explains, its author sees a warning on the
changed lines, or an error if the step is broken.

## Before each commit

A hook can stop a commit that breaks a step, for example by renaming a function that a
tour explains. With the [pre-commit](https://pre-commit.com) tool, add this to
`.pre-commit-config.yaml`, then run `pre-commit install`:

```yaml
repos:
  - repo: https://github.com/sopopoola/learntour
    rev: v0.2.0   # the first version with this hook
    hooks:
      - id: learntour
```

The tool shows the output of a hook only when it fails. To see warnings about `stale` steps
too, add `verbose: true` below the `id`.

Without the tool, put this in `.git/hooks/pre-commit` and make the file executable:

```bash
#!/bin/sh
exec learntour check
```

This version checks the files in your folder, including changes you have not staged.

Do not add `--strict` in a hook. `review` compares a step with the last commit, so a step
whose code you are changing stays `stale` until you commit, and `--strict` would stop that
commit. Commit first, then review.

## When a step is stale

Its code changed. Read the step next to the new code, and update the explanation if it no
longer fits. After committing the code, record the review:

```sh
learntour review overview --step 2
```

Do this in the same pull request, while the change is fresh. In our
[evaluation](../evaluation.md), most explanations were still right after such a change, so
this usually takes a minute.

## When a step is broken

Its file or symbol is gone.

- **Renamed or moved:** correct `file` or the anchor's `symbol` in the tour file.
- **Removed:** rewrite the step for the code that took over, or delete it.

Then review it, as above. `learntour explain broken` shows this in the terminal.

## When only line numbers are out of date

The code moved, but did not change. This updates all tours at once:

```sh
learntour sync
```
