# Roadmap

LearnTour 0.1 can create tours from the command line (`init`, `new`, `add`) and
check them against the code. The next releases make starting easier still, make
the check more precise, and grow `.learn/` beyond tours.
Each item below is sized to become one or a few issues; items marked
**good first issue** need no knowledge of the internals.

## 0.2: Easy to start (authoring)

The goal: a maintainer goes from nothing to a checked tour in five minutes,
without writing JSON by hand.

| Feature | What it does | Why |
|---|---|---|
| `learntour suggest-anchors` | For existing CodeTour steps with only a `line`, proposes the enclosing symbol as the anchor | Upgrades the many tours already on GitHub in one command |
| `learntour list` | Shows tours in prerequisite order with level, objectives, and status counts | A table of contents for learners and maintainers |
| `learntour explain STATUS` | Prints what a status means and what to do about it | **good first issue** |
| Tagged GitHub Action | `uses: sopopoola/learntour@v0` with documented inputs | One-line CI setup |
| Pre-commit hook | Runs `check` before each commit | Catch broken steps before pushing. **good first issue** |
| Documentation site | Tutorial, format reference, recipes ("tour for a new contributor", "tour of a single request") | Lower the barrier for maintainers |

## 0.3: Precise checks

The [evaluation](docs/evaluation.md) found that `broken` flags were always real
but most `stale` flags were not. These features aim to reduce false alarms
without missing real problems.

| Feature | What it does | Why |
|---|---|---|
| Parser-based anchors (tree-sitter) | Resolve symbols with real parsers for JavaScript/TypeScript, Java, Go, Rust, and more languages | Pattern matching misses some declarations; parsers also make new languages cheap to add |
| More languages | C#, C/C++, Kotlin, Ruby, PHP, Swift | **good first issue** per language once parsing is pluggable |
| Ignore comment-only and signature-only changes (optional) | Report these as `ok` or a lower-priority `touched` status | Many false alarms were added parameters or comments |
| Anchors on regions | Anchor to a named block inside a function (`Router.dispatch#lookup`) or a marked comment | Explain one part of a long function without flagging every edit to it |
| Claim checks | A step can list the symbols its explanation mentions (`"mentions": ["render_sitemap"]`); flag when the anchored code stops calling them | The one real `stale` case in zola: rendering moved to another function, which a claim check would have caught |
| Dependency-aware staleness (optional) | Also flag a step when a function its anchor calls changes substantially | Catch explanations that go wrong because of code outside the anchor |
| Rename following | When git detects a moved file or renamed symbol, propose the updated anchor with `learntour fix` | Turns many `broken` steps into one-command fixes |
| Evaluation harness | Make `replay` plus human judgments a repeatable benchmark for precision and recall | Lets contributors measure whether a change to the check helps |

## 0.4: Pull request workflow

| Feature | What it does | Why |
|---|---|---|
| Pull request comment bot | Posts one summary comment listing affected steps, with links to each explanation | Authors see what to re-read without opening logs |
| `learntour review --interactive` | Shows the code diff since review next to the explanation, step by step, and records the decision | Makes re-review a two-minute task |
| Ownership | Optional `owners` per tour; the bot mentions them on stale steps | Someone is responsible for each tour |
| Draft explanations with an AI model (opt-in) | Proposes an updated explanation from the code diff for a maintainer to accept or edit; never commits on its own | Lowers the cost of keeping tours current, while maintainers keep control |
| GitLab CI and other platforms | Templates and annotation formats beyond GitHub | Reach projects outside GitHub |

## 0.5: Beyond tours, the rest of `.learn/`

| Feature | What it does | Why |
|---|---|---|
| Glossary (`.learn/glossary.yaml`) | Project terms, each linked to the code that implements it; checked like tour steps; flags new identifiers used often but never defined | Newcomers' most common need after orientation |
| Design-rationale links (`.learn/rationale/`) | Ties decision records (ADRs) to the code they explain; warns a pull request author who changes code that has a record | Design rationale is rarely findable from the code |
| Architecture map (`.learn/map.yaml`) | Maintainers declare components and their dependencies; CI compares this with the real module or import graph | Keeps the architecture overview honest |
| Executable checkpoints | A checkpoint can be a small test or task ("make this failing test pass") that CI keeps working | Learners get real feedback; maintainers know exercises still run |
| Worked examples from history | Turns a merged pull request into a step-by-step "how this change was made" tour draft | Examples of real changes, at low authoring cost |
| `.learn/` specification | A versioned, documented spec for the whole folder, independent of this tool | Lets other tools read and write the same files |

## Later: adapting to each learner

| Feature | What it does | Why |
|---|---|---|
| Editor extension | A VS Code extension (or CodeTour contribution) that plays LearnTour fields: checkpoints, fading, prerequisites | Learners use tours where they read code |
| Learner progress | Local, private record of passed checkpoints, used for fading and "what next" | Personalization without sending data anywhere |
| Learning paths by task | Recommend the next tour, or a good first issue, from a learner's goal and progress | Guide newcomers to the right part of a large codebase |
| AI assistant integration (MCP server) | Exposes `.learn/` to coding assistants, so their answers follow the maintainers' tours, terms, and decisions | Assistants then build on maintainers' explanations instead of guessing |
| Static site | `learntour render --html` publishes tours, glossary, and map as a browsable site | Read tours without an editor |
| Learnability report | Summarize what learning material a repository has and how current it is | A health check maintainers can track over time |

## Principles

- **CodeTour compatible.** Never break a tour for the CodeTour extension.
- **Maintainers decide.** Automation proposes; a person confirms what a learner reads.
- **Small core.** The core check stays a single file with no dependencies beyond
  Python and git. Parsers, bots, and AI features are optional extras.
- **Private by default.** Nothing about learners leaves their machine.
