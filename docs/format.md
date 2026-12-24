# Tour format

A LearnTour tour is a [CodeTour](https://github.com/microsoft/codetour) tour
file (`*.tour`, JSON) with extra fields. LearnTour never removes or renames a
CodeTour field, so the CodeTour extension can still record and play every tour.
[`schema/learntour.schema.json`](../schema/learntour.schema.json) validates the
format in editors that support JSON Schema.

## Where tours live

LearnTour reads `.learn/tours/` when that folder exists, and otherwise CodeTour's
`.tours/`, so existing tours can be upgraded in place. `--tours DIR` selects any
other folder.

The CodeTour extension does not look in `.learn/tours/` by itself. It needs this
line in `.vscode/settings.json`, which `learntour init` adds when you have no
settings file yet:

```json
{ "codetour.customTourDirectory": ".learn/tours" }
```

`.learn/` is meant as a conventional home for all of a repository's learning
material: tours today, and later a glossary, links to design records, and an
architecture map (see the [roadmap](../ROADMAP.md)).

## Tour fields

```json
{
  "title": "How a request is handled",
  "learning": {
    "id": "request-lifecycle",
    "objectives": ["Trace one request from the router to its handler"],
    "prerequisites": ["overview"],
    "level": "beginner"
  },
  "steps": [ ... ]
}
```

| Field | Required | Meaning |
|---|---|---|
| `learning.id` | no | Stable identifier that other tours use as a prerequisite. Default: the file name without `.tour` |
| `learning.objectives` | no | What the learner should be able to do after the tour |
| `learning.prerequisites` | no | Ids of tours to take first. `validate` reports unknown ids and cycles; `list` and `render` order tours accordingly |
| `learning.level` | no | `beginner`, `intermediate`, or `advanced` |

## Step fields

```json
{
  "file": "src/server/router.py",
  "line": 5,
  "description": "Every request enters here ...",
  "anchor": { "symbol": "Router.dispatch" },
  "checkpoint": { "question": "Which handler serves /health?", "answer": "health" },
  "fade": 2,
  "reviewed": "6a6e8a10a17d",
  "fingerprint": "5ee67b84c1f02f0e76f9c7ee0fb7b5b06ae0d1d1"
}
```

| Field | Meaning |
|---|---|
| `file`, `line`, `description` | CodeTour's own fields. `sync` keeps `line` up to date from the anchor |
| `anchor.symbol` | The code element the step explains, as a dotted name: `serve`, `Router`, `Router.dispatch`. Unlike `line`, it survives code moving |
| `checkpoint` | A question that tests understanding: a string, or `{"question": ..., "answer": ...}` |
| `fade` | Once a learner has passed this many checkpoints, `render` shows a prompt to recall the explanation instead of the explanation itself |
| `reviewed` | The commit at which a maintainer last confirmed the step matches the code. Set by `learntour review` |
| `fingerprint` | Hash of the anchored code at the `reviewed` commit. Written by `learntour review`; not meant to be edited. It is used only when that commit no longer exists |

### When the reviewed commit no longer exists

Squash and rebase merges discard the commits of a branch, including one a step
was reviewed at. `check` then compares the code with `fingerprint` instead. The
result is the same, but the message cannot say how many lines changed. If you
write `reviewed` by hand, there is no fingerprint; run `learntour review` to add
one.

### How symbols are matched

- **Python:** the `ast` module. `Router.dispatch` is a method of class `Router`.
- **JavaScript and TypeScript:** functions, classes, interfaces, enums, namespaces, methods,
  and `const`/`let`/`var` declarations; braces are matched to find the end.
- **Java:** classes, interfaces, enums, records, and methods; `Class.method`. `Router` is the whole class, and
  `Router.Router` its constructor.
- **Go:** functions, types, `var` and `const` declarations, and methods; `Type.Method` matches a method whose
  receiver is `Type` or `*Type`.
- **Rust:** `fn`, `struct`, `enum`, `trait`, `mod`, `union`, `const`, `static`; `Type.method` matches a
  function inside an `impl Type` or `impl Trait for Type` block.

### How anchors are suggested

`learntour suggest-anchors` proposes the innermost symbol around a step's `line`.
A comment or annotation right above a declaration counts as part of it.

The line is looked up in the code it was recorded for: the commit or tag in
CodeTour's `ref` field, or else the oldest commit since which the step has had
the same file and line. The symbol must still exist in the current code.

A step is skipped, with the reason, when an anchor could match other code: outside
any symbol, in an overload other than the first, in a Python property's setter, or
in a block whose declaration is not recognized. Steps that use CodeTour's `pattern`
instead of `line` are skipped too.

`--apply` adds `anchor` and leaves `line` alone. `sync` later moves `line` to the
start of the symbol, so steps that share a symbol end up on the same line; the
command lists them.

### Whitespace

Comparisons ignore whitespace-only changes, so reformatting does not mark a step
stale.

## Step statuses

`learntour explain STATUS` says what to do about each one.

| Status | Meaning | `check` |
|---|---|---|
| `ok` | Anchored code unchanged since review | passes |
| `drift` | Code unchanged but moved; `line` is out of date (run `sync`) | passes |
| `unanchored` | Step has only a line number (run `suggest-anchors`) | passes, with a warning |
| `unreviewed` | Never reviewed, or the symbol did not exist at the reviewed commit | passes; fails with `--strict` |
| `stale` | Anchored code changed since review; the message reports lines added and removed | passes, with a warning; fails with `--strict` |
| `broken` | File or symbol no longer exists, with a rename hint when git detects a move | fails |

What the check guarantees: no step outlives a change to the code it is
anchored to without being flagged. What it does not guarantee: that an
explanation is still correct (a stale step may be fine), or that it notices
changes elsewhere in the code that make an explanation wrong.
