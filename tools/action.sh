#!/usr/bin/env bash
# What the GitHub Action runs. action.yml sets LEARNTOUR_PYTHON (3.11 or later) and the inputs
# TOURS, STRICT, and REPO.
case "$STRICT" in
  true | false) ;;
  *)
    echo "::error title=LearnTour::strict must be true or false, not '$STRICT'"
    exit 2
    ;;
esac

PYTHONPATH="$(cd "$(dirname "$0")/../src" && pwd)"
export PYTHONPATH
# -P: do not import modules from the repository being checked
learntour=("$LEARNTOUR_PYTHON" -P -m learntour)
[ -n "$REPO" ] && learntour+=(--repo "$REPO")
[ -n "$TOURS" ] && learntour+=(--tours "$TOURS")
check=(check --format github)
[ "$STRICT" = true ] && check+=(--strict)

# Run both, so that a problem in a tour's structure does not hide broken steps.
status=0
"${learntour[@]}" validate || status=1
"${learntour[@]}" "${check[@]}" || status=1
exit $status
