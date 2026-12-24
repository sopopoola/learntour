# A tour of a single request

**Goal:** the learner can follow one thing through the whole system: a request, a command,
a file being built, or a message in a queue.

This kind of tour shows how the parts work together, which an overview cannot. The
[example tours](https://github.com/sopopoola/learntour/tree/main/examples) follow
`pip install`, `zola build`, and the life of a certificate in cert-manager.

## Choose one real example

Pick the most ordinary case, and name it in the tour: "a request for `/health`", not "a
request". Leave out errors, caching, and special cases. They can have tours of their own.

```sh
learntour new "Life of a request" --level intermediate \
  --objective "Trace a request for /health from the socket to the response" \
  --prerequisite overview
```

`--prerequisite` tells learners which tour to take first, and puts this one after it in
`learntour list`.

## Follow the code as it runs

Put a breakpoint in the handler, or read from the entry point down, and write down each
function that the example passes through. Then keep only the ones where something is
*decided* or *changed*. Five to eight steps are usually enough.

Add them in the order in which they run, not the order of the files:

```sh
learntour add life-of-a-request src/server.py Server.accept "The request for /health arrives here as text."
learntour add life-of-a-request src/router.py Router.dispatch "The path decides which handler gets the request."
learntour add life-of-a-request src/health.py health "The handler returns plain text, not a response object."
```

If you missed one, `--position` puts it where it belongs:

```sh
learntour add life-of-a-request src/server.py parse "The text becomes a Request object." --position 2
```

## Connect the steps

Begin each explanation with what arrives from the step before, and end it with what is
handed on. A learner should be able to answer "where is the request now?" at every step.

## Let help fade

Later steps can ask more of learners than the first ones. `--fade 3` hides an explanation
from people who have passed three checkpoints, and asks them to explain the code themselves:

```sh
learntour add life-of-a-request src/server.py Server.respond "The text is sent back, and the connection closes." --fade 3
```

CodeTour does not know about fading, so write a version of the tours for a learner who has
passed three checkpoints:

```sh
learntour render --passed 3
```

The result is in `.tours-rendered/`. Your own tours are unchanged.
