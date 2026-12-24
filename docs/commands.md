# Commands

`learntour COMMAND --help` shows the options of a command. These two work with every command,
and come before its name, as in `learntour --tours docs/tours check`:

| Option | What it does |
|---|---|
| `--repo PATH` | The repository, or a package inside it (default: the git repository you are in) |
| `--tours DIR` | The tour folder (default: `.learn/tours` if it exists, else `.tours`) |

`learntour --version` prints the version. Only `init`, `new`, and `add` ask questions, and only
in a terminal, so every command can run in a script.

## `init`

Sets up a repository: a starter tour, a CI workflow for GitHub, and the VS Code setting that
lets CodeTour find the tours. It never overwrites a file. If you already have CodeTour tours in
`.tours/`, they stay there, and `init` offers to add learning metadata to them.

| Option | What it does |
|---|---|
| `--yes` | Add learning metadata to existing tours without asking |
| `--no-ci` | Do not create the workflow |

## `new`

`learntour new TITLE` creates a tour without steps. In a terminal, it asks for what you leave
out.

| Option | What it does |
|---|---|
| `--id ID` | Identifier and file name (default: made from the title) |
| `--objective TEXT` | What the learner can do after the tour. Repeat it for more |
| `--level LEVEL` | `beginner`, `intermediate`, or `advanced` |
| `--prerequisite ID` | A tour to take first. Repeat it for more |

## `add`

`learntour add TOUR FILE SYMBOL EXPLANATION` adds a step, and marks it as reviewed at the
current commit. Without an explanation, it asks for one; with `-`, it reads one from standard
input. For a method, write `Class.method`.

If the code has uncommitted changes, the step is added but not marked as reviewed, and `add`
says what to run after you commit.

| Option | What it does |
|---|---|
| `--checkpoint QUESTION` | A question that tests understanding |
| `--answer TEXT` | The answer to the checkpoint |
| `--fade N` | Hide the explanation from learners who have passed N checkpoints |
| `--position N` | Insert the step as number N (default: at the end) |
| `--unreviewed` | Do not mark the step as reviewed. Use this when a script or an AI model wrote the explanation, so that a person still has to confirm it |

## `list`

Shows the tours in the order to take them, with their level, objectives, prerequisites, and how
many steps have each [status](statuses.md). It exits 0 even if steps are broken; use `check` to
fail a build.

| Option | What it does |
|---|---|
| `--format FORMAT` | `text` (default), or `json` for scripts |

## `validate`

Checks the tour files themselves: titles, levels, prerequisites (including cycles), and that the
commits at which steps were reviewed exist. Exits 1 if there is an error.

## `check`

Compares every step with the code, and reports a [status](statuses.md) for each. Exits 1 if a
step is broken.

| Option | What it does |
|---|---|
| `--strict` | Also fail on `stale` and `unreviewed` steps |
| `--format FORMAT` | `text` (default) leaves out steps that are `ok`, `text-all` shows them, `json` is for scripts, and `github` prints annotations for a pull request |

## `explain`

`learntour explain STATUS` says what a status means and what to do about it. Without a status, it
lists them all.

## `suggest-anchors`

`learntour suggest-anchors [TOUR]` proposes a symbol for each step that has only a line number. It
changes nothing unless you add `--apply`. See
[Upgrade CodeTour tours](recipes/upgrade-codetour.md).

| Option | What it does |
|---|---|
| `--step N` | Only this step. Needs a tour. Repeat it for more |
| `--apply` | Add the proposed anchors. The steps still need a review |

## `sync`

Updates the line numbers of all tours from their anchors, so that CodeTour opens each step at the
right place.

## `review`

`learntour review TOUR` records that a person confirmed the steps of a tour. Commit the code first:
the steps are compared with a commit, not with your open files.

| Option | What it does |
|---|---|
| `--step N` | Only this step (default: all). Repeat it for more |
| `--at COMMIT` | The commit to record (default: the last one) |

## `render`

Writes plain CodeTour files for one learner, with checkpoints shown, explanations faded, and the
tours linked in the order to take them. Your own tours are unchanged.

| Option | What it does |
|---|---|
| `--passed N` | How many checkpoints the learner has passed (default: 0) |
| `--out DIR` | Where to write the files (default: `.tours-rendered`) |

## `replay`

Runs `check` over past commits, to see how a tour would have aged. It writes one row for each
change of status, and prints a summary. [How tours age](evaluation.md) uses it.

| Option | What it does |
|---|---|
| `--from COMMIT` | The commit that the tours were reviewed at |
| `--to COMMIT` | The last commit to check (default: the last one) |
| `--every N` | Check only every Nth commit |
| `--out FILE` | Where to write the rows (default: `replay.csv`) |
