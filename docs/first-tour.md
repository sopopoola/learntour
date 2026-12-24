# Your first tour

In this tutorial you write a tour of a very small web server, check it against the
code, and see what happens when the code changes. It takes about ten minutes.

You need Python 3.9 or later and git. Install LearnTour:

```sh
pip install learntour
```

## 1. Get some code to explain

Make a folder for the example, and turn it into a git repository:

```console
$ mkdir hello-server
$ cd hello-server
$ git init -q
```

Create two files in it. The first is `server/router.py`:

```python title="server/router.py"
class Router:
    """Finds the handler for a request."""

    def __init__(self):
        self.routes = {}

    def add(self, path, handler):
        self.routes[path] = handler

    def dispatch(self, path):
        handler = self.routes[path]
        return handler()
```

The second is `server/app.py`:

```python title="server/app.py"
from router import Router


def health():
    return "ok"


def main():
    router = Router()
    router.add("/health", health)
    print(router.dispatch("/health"))


if __name__ == "__main__":
    main()
```

Commit them. LearnTour records the commit at which each explanation was right, so the
code has to be committed first:

```console
$ git add .
$ git commit -qm "Add a small server"
```

## 2. Set up the repository

`init` creates a first, empty tour called Overview. It asks what a learner can do after
taking it. Type one objective per line, and leave the last one blank:

```console
$ learntour init
Starter tour: Overview
After this tour, the learner can ... (one per line, blank line to finish)
  objective: Find where the server starts
  objective: Explain how a request reaches its handler
  objective:
created   .learn/tours/overview.tour
created   .vscode/settings.json
created   .github/workflows/learntour.yml

next: learntour add overview FILE SYMBOL "explanation"
The CI workflow fails until the tour has its first step.
```

It created three files:

- the tour, in `.learn/tours/`
- a workflow that checks your tours on GitHub on every pull request
- a setting that lets the [CodeTour](https://github.com/microsoft/codetour) extension for
  VS Code find the tours.

**Tip:** good objectives start with something that a person can do and you can see: *find*,
*trace*, *explain*. "Understand the router" is hard to check.

## 3. Add steps

A step explains one piece of code. Give the tour, the file, the symbol to explain, and
the explanation:

```console
$ learntour add overview server/app.py main "The program starts here. It registers one route and sends a request to it."
added step 1 to overview.tour: server/app.py:8, reviewed at 837e827f5425
$ learntour add overview server/router.py Router.dispatch "Every request comes through here. It looks up the handler for the path and calls it." --checkpoint "Which handler answers /health?" --answer "health, in app.py"
added step 2 to overview.tour: server/router.py:10, reviewed at 837e827f5425
```

LearnTour found the line of each symbol, and recorded that you reviewed the step at the
current commit. The *checkpoint* is a question that lets learners test themselves.

## 4. Check the tour

`check` compares every step with the code:

```console
$ learntour check
summary: 2 ok (2 steps)
```

`list` shows what a newcomer will find:

```console
$ learntour list
1. Overview (overview)
   beginner, 2 steps: all ok
   - Find where the server starts
   - Explain how a request reaches its handler

1 tour, 2 steps: all ok
```

Commit the tour with the code it explains:

```console
$ git add .
$ git commit -qm "Add a tour of the server"
```

To take the tour, open the folder in VS Code with the CodeTour extension installed, and
start *Overview* from the CodeTour view.

## 5. Change the code

Now be the colleague who has never heard of the tour. In `server/router.py`, give
`Router.dispatch` an answer for unknown paths:

```python title="server/router.py"
class Router:
    """Finds the handler for a request."""

    def __init__(self):
        self.routes = {}

    def add(self, path, handler):
        self.routes[path] = handler

    def dispatch(self, path):
        handler = self.routes.get(path)
        if handler is None:
            return "not found"
        return handler()
```

Then check the tour again:

```console
$ learntour check
stale      overview.tour step 2   Router.dispatch changed since 837e827f5425 (+3/-1 lines); update the explanation if needed, then re-review
summary: 1 ok, 1 stale (2 steps)
```

The step is *stale*: its code changed after you reviewed it. That does not mean that the
explanation is wrong, so `check` warns and does not fail. `explain` tells you what to do:

```console
$ learntour explain stale
stale: the code this step explains changed after the step was last reviewed.

The explanation may still be right. Most changed code still matches its
explanation, so treat this as a prompt to re-read, not as an error.

What to do:
  1. Read the step next to the current code.
  2. Update the explanation in the tour file if it no longer fits.
  3. Record the review: learntour review TOUR --step N

In check: a warning. Fails with --strict.
```

Here the explanation is still true, but it leaves out the new case. Open
`.learn/tours/overview.tour`, and add this sentence to the end of the second step's
`description`: *Unknown paths get "not found".* In JSON, write the quotation marks as `\"`.

Commit the code, then record that you reviewed the step:

```console
$ git commit -qam "Answer unknown paths"
$ learntour review overview --step 2
marked 1 steps of overview.tour reviewed at 5da13aa05c4f
$ learntour check
summary: 2 ok (2 steps)
$ git commit -qam "Review the tour"
```

## 6. Break the tour

In `server/app.py`, rename `main` to `run`:

```python title="server/app.py"
from router import Router


def health():
    return "ok"


def run():
    router = Router()
    router.add("/health", health)
    print(router.dispatch("/health"))


if __name__ == "__main__":
    run()
```

Check once more:

```console
$ learntour check
broken     overview.tour step 1   symbol main not found in server/app.py
summary: 1 ok, 1 broken (2 steps)
```

A *broken* step sends learners to code that is not there, so `check` fails. In a pull
request, the author of the change finds out before it is merged, not a newcomer six
months later.

To fix it, change `"main"` to `"run"` in the step's `anchor` in
`.learn/tours/overview.tour`. Then commit, and review the step as before.

## What next

- Write [a tour for new contributors](recipes/new-contributors.md) to a real project.
- [Keep tours current](recipes/keep-current.md) with GitHub or a git hook.
- Look up a [command](commands.md), a [status](statuses.md), or the
  [tour format](format.md).
