# A tour for new contributors

**Goal:** someone who has never seen the project can find their way around it, and knows
where to make a first change.

## Decide what they should be able to do

Write two or three objectives before you choose any code. Each should be something the
learner can show, for example:

- Find where the program starts.
- Name the main parts and what each is responsible for.
- Run the tests of one part.

Anything that does not serve an objective belongs in another tour, or in none.

```sh
learntour new "Overview" --level beginner \
  --objective "Find where the program starts" \
  --objective "Name the main parts and what each is responsible for"
```

If you ran `learntour init`, you already have an empty Overview tour to use.

## Choose five to ten steps

Go from the outside in, so that each step builds on the one before:

1. **The entry point:** what runs first.
2. **The main parts:** one step for each, at the class or function that best represents it.
3. **How the parts meet:** the place where one hands over to another.
4. **A typical change:** a function like the ones that contributors usually add or edit.

Anchor each step to the smallest symbol that makes the point. A step on a large class goes
[stale](../statuses.md#stale) with every edit to it; a step on one method does not.

```sh
learntour add overview src/main.py main "The program starts here. It reads the settings, then hands over to the router."
```

## Explain why, not what

The learner can read the code. Tell them what it does not say:

| Instead of | Write |
|---|---|
| "This loops over the plugins." | "Plugins load in this order because later ones may override earlier ones." |
| "This is the cache." | "Look here first when a page shows old data." |

Two to four sentences are enough. If a step needs more, split it.

## Add a few checkpoints

A question at the end of a step lets learners notice what they missed. Ask for something
that they can work out from the code in front of them:

```sh
learntour add overview src/router.py Router.dispatch "Every request comes through here." \
  --checkpoint "What happens to a request for an unknown path?" \
  --answer "The router returns a 404 page."
```

## Try it on a person

Ask someone new to take the tour while you watch, and say nothing. Every place where they
stop or guess is a step to improve. Then see it the way learners find it:

```sh
learntour list
```

Link the tour from your contributing guide, and [keep it current](keep-current.md).
Continue with [a tour of a single request](single-request.md), which goes deeper.
