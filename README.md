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

## Quick start

In your repository, with the code you want to explain committed:

```sh
learntour init
learntour add overview src/server/router.py Router.dispatch "Every request enters here. It looks up the handler for the path and calls it."
learntour check
```

`init` creates a starter tour in `.learn/tours/`, a workflow that checks tours on GitHub, and
the VS Code setting that lets CodeTour find them. It never overwrites a file. `add` finds the
line of the symbol and records that the explanation matches the current commit. `check`
compares every step with the code: it fails when a step's code is gone, and warns when the
code changed since the last review.

## Documentation

| You want to | Read |
|---|---|
| Try it in ten minutes | [Your first tour](https://sopopoola.github.io/learntour/first-tour/) |
| Help new people into your project | [A tour for new contributors](https://sopopoola.github.io/learntour/recipes/new-contributors/) |
| Explain how one thing works from start to end | [A tour of a single request](https://sopopoola.github.io/learntour/recipes/single-request/) |
| Use tours you already recorded with CodeTour | [Upgrade CodeTour tours](https://sopopoola.github.io/learntour/recipes/upgrade-codetour/) |
| Check tours in CI or before each commit | [Keep tours current](https://sopopoola.github.io/learntour/recipes/keep-current/) |
| Look something up | [Commands](https://sopopoola.github.io/learntour/commands/), [statuses](https://sopopoola.github.io/learntour/statuses/), [tour format](https://sopopoola.github.io/learntour/format/) |

LearnTour explains code in Python, JavaScript, TypeScript, Java, Go, and Rust.

## Examples

[examples/](https://github.com/sopopoola/learntour/tree/main/examples/) has tours for three real projects (pip, zola,
cert-manager) and the result of replaying the check over a year of their
history. [How tours age](https://sopopoola.github.io/learntour/evaluation/) describes what we found.

## Contributing

Contributions are welcome, especially support for more languages and the items
in [ROADMAP.md](https://github.com/sopopoola/learntour/blob/main/ROADMAP.md). See [CONTRIBUTING.md](https://github.com/sopopoola/learntour/blob/main/CONTRIBUTING.md).

## License

[MIT](https://github.com/sopopoola/learntour/blob/main/LICENSE)
