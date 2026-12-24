# Releasing LearnTour

Pushing a version tag builds the package, tests it, publishes it to PyPI, and adds
the single-file `learntour.pyz` to the GitHub release, creating the release if there
is none ([release.yml](../.github/workflows/release.yml)). It also moves the tag that
the GitHub Action is used by, such as `v0`, to the release, and publishes the
[documentation site](https://sopopoola.github.io/learntour/).

## Once, before the first release

1. On PyPI, open **Publishing** in your account sidebar and add a pending GitHub
   publisher: project `learntour`, owner `sopopoola`, repository `learntour`,
   workflow `release.yml`, environment `pypi`. This does not reserve the name;
   the first release does.
2. On GitHub, create an environment called `pypi` in the repository settings. Add
   yourself as a required reviewer to confirm each release by hand.
3. For the documentation site, open **Settings > Pages** and set the source to
   **GitHub Actions**. Then open **Settings > Environments > github-pages**, and add a
   deployment rule for tags with the pattern `v*.*.*`. Without it, GitHub refuses to
   publish the site from a release.

## Every release

1. Set `VERSION` in `src/learntour/__init__.py`, for example to `0.1.0`. The package and
   the workflow that `learntour init` writes both take their version from it.
2. In `CHANGELOG.md`, set the release date.
3. Commit, wait for the tests, then tag:

   ```
   git tag v0.1.0 && git push origin main v0.1.0
   ```

4. Check that every job of the release workflow passed. If only `action-tag` failed,
   move the tag by hand:

   ```
   git fetch --tags --force && bash tools/move_action_tag.sh v0.1.0
   ```

5. Set `VERSION` to the next development version, for example `0.2.0.dev0`.

When the minor version changes, also update the `rev` of the pre-commit example in
`docs/recipes/keep-current.md`, and regenerate `examples/ci/learntour.yml`; a test fails until it matches.
When the major version changes, also update the `sopopoola/learntour@v0` examples in
`docs/recipes/keep-current.md` and `action.yml`.

## Correcting the documentation between releases

On GitHub, open **Actions > docs**, choose **Run workflow**, and pick a branch. This publishes
the pages as they are on that branch. `main` may describe features that are not released yet;
to avoid that, make a branch from the release tag, correct the page there, and pick that
branch. The `github-pages` environment must allow the branch.
