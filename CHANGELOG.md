# Changelog

## Unreleased

- Fixed: `init` run from a development version wrote a workflow that installs a
  version that is not on PyPI yet. It now installs the newest released one.

## 0.2.0 (2026-12-24)

- A [documentation site](https://sopopoola.github.io/learntour/) with a tutorial,
  recipes, and a reference. The README is now a short introduction that links to it.
- GitHub Action: use it as `sopopoola/learntour@v0`, which is always the newest 0.x
  release. The new `repo` input checks a package inside a larger repository. A problem
  that `validate` finds no longer hides broken steps, later steps of the job keep
  their own Python version, and `strict` accepts only `true` or `false`.
- A hook for the [pre-commit](https://pre-commit.com) tool stops commits that break a
  step. The documentation also shows how to use a plain git hook.
- `explain` says what a status that `check` reports means and what to do about it.
  Without a status, it lists them all.
- `list` shows tours in prerequisite order with their level, objectives, and how
  many steps have each status. `--format json` prints the same for scripts.
- `suggest-anchors` proposes a symbol anchor for each step that has only a line
  number, using the code the line was recorded for. `--apply` adds them.
- Fixed: an anchor to a Java class that declares a constructor, such as `Router`,
  resolved to the constructor, so `check` missed changes to the rest of the class.
  It now resolves to the class; use `Router.Router` for the constructor. Java types
  with an annotation on the same line, or declared `non-sealed` or `strictfp`, are
  found too.

  After upgrading, steps already anchored to such a class can report:
  - `drift`, when `line` points at the constructor. Run `learntour sync`.
  - `stale`, when the class changed outside its constructor since the review. The
    earlier version missed these changes, so re-read the explanation.
  - `stale` even though nothing changed, when the reviewed commit no longer exists
    (for example, after a squash merge), because the stored `fingerprint` covers
    only the constructor. Run `learntour review` once the explanation is confirmed.

  If a step was meant to explain the constructor, change its anchor to
  `Router.Router`.

- The code is now a package, `src/learntour/`, instead of the single file
  `src/learntour.py`. The `learntour` command and `import learntour` work as before,
  and `python -m learntour` works too. If you copied the single file into your
  repository, replace it with `learntour.pyz`, which each release now includes.

## 0.1.0 (2026-12-23)

First public release.

- Tour format: CodeTour tours plus `learning` metadata (objectives, prerequisites,
  level) and step fields `anchor`, `checkpoint`, `fade`, `reviewed`, and
  `fingerprint`.
- Create tours: `init` sets up a repository and can add learning metadata to
  existing CodeTour tours; `new` creates a tour; `add` adds a step and marks it as
  reviewed.
- Keep them current: `validate`, `check`, `sync`, and `review`. Reviews survive
  squash and rebase merges.
- `render` adapts tours to a learner, and `replay` shows how a tour would have aged.
- Symbol anchors for Python, JavaScript/TypeScript, Java, Go, and Rust.
- GitHub annotations (`check --format github`), a reusable action, and a workflow template.
- Examples: tours for pip, zola, and cert-manager, with a year-long replay and
  judgments of every flag.
