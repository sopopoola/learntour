#!/usr/bin/env bash
# Point the tag that the GitHub Action is used by, such as v0, at a release: move_action_tag.sh v0.2.0
# Does nothing if a newer release with the same major version exists. Needs all version tags.
set -euo pipefail
release=${1:-}
if ! [[ $release =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "usage: move_action_tag.sh vMAJOR.MINOR.PATCH" >&2
  exit 2
fi
major=${release%%.*}
newest=$(git tag --list "$major.*.*" | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -1)
if [ "$release" != "$newest" ]; then
  echo "$major stays where it is: $newest is newer than $release"
  exit 0
fi
git tag --force "$major" "$release^{commit}"
git push --force origin "refs/tags/$major"
