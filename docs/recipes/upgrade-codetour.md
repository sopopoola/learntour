# Upgrade CodeTour tours

You already have tours recorded with CodeTour, and want to know when they stop matching
the code. Your tours stay where they are, and CodeTour can still play them.

CodeTour records only a line number for each step. LearnTour needs an *anchor*, the name
of the function or class that the step explains, to notice when that code changes.

## The example

This page uses one file and one tour with three steps. To follow along, make a folder
for them:

```console
$ mkdir shop
$ cd shop
$ git init -q
```

This is `shop.py`:

```python title="shop.py"
import json


def load(path):
    with open(path) as f:
        return json.load(f)


class Cart:
    def __init__(self):
        self.items = []

    def total(self):
        return sum(item["price"] for item in self.items)
```

This is `.tours/shop.tour`:

```json title=".tours/shop.tour"
{
  "$schema": "https://aka.ms/codetour-schema",
  "title": "How the shop works",
  "steps": [
    { "file": "shop.py", "line": 1, "description": "Products are stored as JSON." },
    { "file": "shop.py", "line": 5, "description": "This reads them." },
    { "file": "shop.py", "line": 14, "description": "The total of a cart." }
  ]
}
```

Commit both:

```console
$ git add .
$ git commit -qm "Shop with a tour"
```

## 1. See what LearnTour suggests

```console
$ learntour suggest-anchors
skip      shop.tour step 1   shop.py:1  not inside a named symbol
propose   shop.tour step 2   shop.py:5  load (lines 4-6)
propose   shop.tour step 3   shop.py:14  Cart.total (lines 13-14)
summary: 2 proposed, 1 skipped
next: learntour suggest-anchors --apply
```

Nothing has changed yet. For each step, you see the symbol around its line. LearnTour
looks at the code as it was when the line was recorded, so this also works when the line
numbers are out of date. When it is not sure, it skips the step and says why.

## 2. Add the anchors

If the suggestions fit the explanations, add them:

```console
$ learntour suggest-anchors --apply
skip      shop.tour step 1   shop.py:1  not inside a named symbol
anchored  shop.tour step 2   shop.py:5  load (lines 4-6)
anchored  shop.tour step 3   shop.py:14  Cart.total (lines 13-14)
summary: 2 anchored, 1 skipped
next: confirm that each explanation matches its symbol, then record it ('check --strict' fails until you do):
  learntour review shop --step 2 --step 3
```

This adds the `anchor` fields and changes nothing else. To accept only some of them, name
the tour and its steps: `learntour suggest-anchors shop --step 2 --apply`.

For a skipped step, name a symbol yourself if there is one that fits. Add it to the step in
the tour file, as in `"anchor": { "symbol": "Cart" }`. A step about something else, such as
an import, can stay as it is; `check` reports it as `unanchored`, and never fails for that.

## 3. Review the steps

LearnTour never decides that an explanation is right. Read each step next to its code, fix
what no longer fits, then record it:

```console
$ learntour review shop --step 2 --step 3
marked 2 steps of shop.tour reviewed at 538497f6092f
$ learntour sync
updated 2 line fields
$ learntour check
unanchored shop.tour step 1   step is tied to a line number, not a symbol; add an anchor
summary: 2 ok, 1 unanchored (3 steps)
```

The last two commands are for the line numbers: `sync` moves each one to the start of its
symbol, where CodeTour will open the step.

## 4. Say what learners get out of it

`init` offers to add learning metadata to your tours. It asks for the objectives of each
one, and creates a workflow that checks the tours on GitHub:

```sh
learntour init
```

Then commit the tours, and set up a way to [keep them current](keep-current.md).
