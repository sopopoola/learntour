# Contributing to LearnTour

Thanks for helping. Bug reports, new language support, documentation, and
features from the [roadmap](ROADMAP.md) are all welcome.

## Set up

```
git clone https://github.com/sopopoola/learntour && cd learntour
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

The tests build small git histories, so git needs a user name and email
configured.

## How the code is organized

The code is a small package, `src/learntour/`, that uses only Python's standard
library. `python tools/build_pyz.py` bundles it into `learntour.pyz`, one file that
users can put in their repository; each release includes it.

| Module | Main parts | What it does |
|---|---|---|
| `symbols.py` | `LANG_BY_EXT`, `resolve()`, `_patterns()` | Find a symbol's line span in a file, per language |
| | `enclosing_symbol()` | Find the symbol around a line |
| `git.py` | `Git`, `Reader` | Read files at any commit |
| `check.py` | `mark_reviewed()`, `fingerprint()` | Record a review so that it outlives its commit |
| | `check_step()`, `check_tours()` | Compare a step with the code and assign a status |
| | `list_tours()` | Table of contents with status counts |
| | `replay()` | Run the check over history, for evaluation |
| `tours.py` | `load_tours()`, `save_tour()`, `ordered()` | Read and write tour files, in prerequisite order |
| | `validate()` | Structure, prerequisites, and reviewed commits |
| | `render()` | Learner-adapted CodeTour files (fading, ordering) |
| `author.py` | `init()`, `CI_WORKFLOW` | Set up a repository. After changing the workflow, update `examples/ci/learntour.yml` to match |
| | `new_tour()`, `add_step()`, `ask()` | Create tours and steps; prompts appear only in a terminal |
| `explain.py` | `STATUSES`, `explain_status()` | What each status means and what to do about it. Update it when `check` changes |
| `suggest.py` | `suggest_anchors()` | Propose anchors for steps without one |
| `cli.py` | `main()` | The command line |

`action.yml` is the GitHub Action, and `tools/action.sh` is what it runs. The `action`
job in `.github/workflows/ci.yml` tries it on GitHub.

## Documentation

`docs/` is the source of the [documentation site](https://sopopoola.github.io/learntour/),
and `mkdocs.yml` is its menu. To see your changes, with Python 3.11 or later:

```
pip install -e ".[docs]"
zensical serve
```

CI builds the site and fails on broken links. `tests/test_docs.py` also checks that:

- every command in the documentation has valid arguments
- `docs/commands.md` and `docs/statuses.md` cover every command, option, and status
- the examples in `docs/first-tour.md` and `docs/recipes/upgrade-codetour.md` print what
  the page says. The test creates each file that has a `title` and runs each `console`
  block, in order

The site is published with each release, so it describes the released version.

## Guidelines

- **Keep the core dependency-free.** Optional features (parsers, bots, AI) go
  behind extras and must degrade gracefully when not installed.
- **Never break CodeTour.** Tours must still load and play in the CodeTour
  extension; add fields, never remove or rename CodeTour's.
- **Add a test with every change.** For a language fix, include the snippet that
  failed to resolve.
- **Prefer reporting over guessing.** When the tool is unsure whether a step
  still holds, it should say so rather than stay silent.

## Adding or fixing a language

1. Map the file extensions in `LANG_BY_EXT`, and add declaration patterns in `_patterns()`,
   both in `symbols.py`.
2. Add a source snippet to `tests/test_learntour.py` covering top-level
   functions, types, methods, and one tricky case.
3. Run `pytest`, and try `learntour check` on a real repository in that language.

## Pull requests

Keep each pull request to one change, describe what it fixes or adds, and link
the issue. By contributing, you agree that your contribution is licensed under
the project's MIT license.

Maintainers: [docs/releasing.md](docs/releasing.md) describes how to publish a
release.

## Code of conduct

This project follows the [Code of Conduct](CODE_OF_CONDUCT.md).
