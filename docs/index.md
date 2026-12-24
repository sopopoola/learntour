# LearnTour

**Code tours that newcomers can learn from, checked against the code like tests.**

A code tour walks a newcomer through a codebase one step at a time: *start here, this is
where a request comes in, this is why it is built this way.* Tours are valuable, and they
rot: the code moves on, and the tour quietly starts explaining code that no longer exists.

LearnTour fixes both halves of that:

- **Tours that teach.** Each tour says what the learner will be able to do, which tours to
  take first, and its level. Steps can carry a checkpoint question, and an explanation can
  fade once a learner no longer needs it.
- **Tours that stay right.** Each step is anchored to a symbol, such as `Router.dispatch`,
  not to a line number. A check fails the pull request when the code of a step disappears,
  and warns when it changed since a maintainer last reviewed the step.

```
$ learntour check
stale      request-lifecycle.tour step 1   Router.dispatch changed since 6a6e8a10a17d (+1/-1 lines); update the explanation if needed, then re-review
broken     request-lifecycle.tour step 2   symbol health not found in src/server/router.py
summary: 1 stale, 1 broken (2 steps)
```

Tours are ordinary [CodeTour](https://github.com/microsoft/codetour) files with a few extra
fields, so the CodeTour extension for VS Code can still record and play them.

## Install

LearnTour needs Python 3.9 or later and git, and nothing else:

```sh
pip install learntour
```

It explains code in Python, JavaScript, TypeScript, Java, Go, and Rust
([details](format.md#how-symbols-are-matched)). Nothing about learners leaves their machine.

## Where to go

| You want to | Read |
|---|---|
| Try it in ten minutes | [Your first tour](first-tour.md) |
| Help new people into your project | [A tour for new contributors](recipes/new-contributors.md) |
| Explain how one thing works from start to end | [A tour of a single request](recipes/single-request.md) |
| Use tours you already recorded with CodeTour | [Upgrade CodeTour tours](recipes/upgrade-codetour.md) |
| Check tours in CI or before each commit | [Keep tours current](recipes/keep-current.md) |
| Look something up | [Commands](commands.md), [statuses](statuses.md), [tour format](format.md) |
| Know how often tours go wrong | [How tours age](evaluation.md) |
