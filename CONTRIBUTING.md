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

Everything is in `src/learntour.py`, on purpose: users can copy one file into
their repository. Its main parts:

| Part | What it does |
|---|---|
| `LANG_BY_EXT`, `resolve()`, `_patterns()` | Find a symbol's line span in a file, per language |
| `Git`, `Reader` | Read files at any commit |
| `mark_reviewed()`, `fingerprint()` | Record a review so that it outlives its commit |
| `check_step()`, `check_tours()` | Compare a step with the code and assign a status |
| `validate()` | Structure, prerequisites, and reviewed commits |
| `init()`, `CI_WORKFLOW` | Set up a repository. After changing the workflow, update `examples/ci/learntour.yml` to match |
| `new_tour()`, `add_step()`, `ask()` | Create tours and steps; prompts appear only in a terminal |
| `enclosing_symbol()`, `suggest_anchors()` | Find the symbol around a line, and propose anchors for steps without one |
| `render()` | Learner-adapted CodeTour files (fading, ordering) |
| `replay()` | Run the check over history, for evaluation |
| `main()` | The command line |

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

1. Map the file extensions in `LANG_BY_EXT`, and add declaration patterns in `_patterns()`.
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
