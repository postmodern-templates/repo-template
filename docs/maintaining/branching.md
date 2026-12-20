# Branching

This project uses [GitHub Flow](https://docs.github.com/en/get-started/using-github/github-flow):
one long-lived branch, `main`, plus a short-lived branch for each change.
After a new major version ships, a maintenance line can keep releasing fixes for the previous
one; see [Maintenance Lines](#maintenance-lines).

## Branches

| Branch | Created by | Lives | Purpose |
| ------ | ---------- | ----- | ------- |
| `main` | Setup | Permanently | Everything that has merged; the source of every release |
| Any other name, such as `fix/login-timeout` | You | Until its pull request merges | One change |
| `renovate/*` | Renovate | Until its pull request merges | One dependency update |
| `knope/release` | The release workflow or pipeline | Rebuilt on each push to `main` | `main`'s release PR; see [Releasing](releasing.md) |
| `release/<major>.x`, such as `release/1.x` | You | While you support that major | A [maintenance line](#maintenance-lines) |
| `knope/release-<major>.x` | The release workflow or pipeline | Rebuilt on each push to its line | The line's release PR |

## Making a Change

- **`main` is always releasable.** Everything on it has passed PR Validation, and any push to
  it can become the next release.
  Nothing lands on `main` except through a pull request; see
  [Branch Protection](#branch-protection).
- **One change per branch, branched from the latest `main`.** Keep it short-lived: open the pull
  request early, merge it once it's green, and delete the branch.
- **Branches stay independent.** Branch from `main`, not from another unmerged branch, so pull
  requests can merge in any order. If `main` moves on, rebase onto it.
- **There are no `develop` or hotfix branches.** A fix for something already released is just
  another branch from `main`.

A change goes through these steps:

1. Branch from the latest `main`.
1. Commit, with each message a [Conventional Commit](https://www.conventionalcommits.org/)
   (`type: summary`). The prek hooks lint and format each commit; see
   [Development](development.md).
1. Push the branch and open a pull request into `main`, titled as a Conventional Commit. PR
   Validation runs on it and has to pass before it can merge.
1. Merge it; on GitHub, it's squash-merged, so its title becomes the commit message on
   `main`.
1. The merge updates the release PR. Whenever you're ready, merge that to publish everything
   that has merged since the last release.

## Maintenance Lines

A maintenance line is a branch, `release/<major>.x`, that releases fixes for an older major
version after a newer one ships. Start one only when people on that major need fixes and
can't move to the new one yet; each line is another branch to backport to, review, and release.

A line takes fixes only. New features and breaking changes go to `main`, and the line's release
PR fails if its commits would bump past its major; see
[Releasing from a Line](releasing.md#releasing-from-a-line).

### Starting a Line

Set the major version the line maintains:

=== "Bash/Zsh/etc"

    ```bash
    MAJOR=1
    ```

=== "PowerShell"

    ```powershell
    $MAJOR = 1
    ```

Then branch from that major's newest release and push the branch:

=== "Bash/Zsh/etc"

    ```bash
    git fetch --tags
    TAG=$(git tag -l "v$MAJOR.*" | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -n 1)
    git switch -c "release/$MAJOR.x" "$TAG"
    git push --set-upstream origin "release/$MAJOR.x"
    ```

=== "PowerShell"

    ```powershell
    git fetch --tags
    $TAG = git tag -l "v$MAJOR.*" | Where-Object { $_ -match '^v\d+\.\d+\.\d+$' } | Sort-Object { [version]$_.Substring(1) } | Select-Object -Last 1
    git switch -c "release/$MAJOR.x" "$TAG"
    git push --set-upstream origin "release/$MAJOR.x"
    ```

On Azure DevOps, add the PR-Validation branch policy from
[Manual Repo Settings](../reference/manual-repo-settings.md) to the new branch, since `main`'s
policies don't cover it.

### Backporting a Fix

Fix `main` first, then bring the fix to the line. That keeps the fix in every later release,
and keeps any `_migrations` step it adds to `copier.yml` running for projects that update
straight past the line's release.

Once the fix has merged to `main`, set the line's major and the fix's commit on `main`:

=== "Bash/Zsh/etc"

    ```bash
    MAJOR=1
    COMMIT=<commit>
    ```

=== "PowerShell"

    ```powershell
    $MAJOR = 1
    $COMMIT = "<commit>"
    ```

Then branch from the line, cherry-pick the fix, and push the branch:

```bash
git fetch origin
git switch -c "backport/$MAJOR.x-$COMMIT" "origin/release/$MAJOR.x"
git cherry-pick -x "$COMMIT"
git push --set-upstream origin HEAD
```

`-x` records the original commit in the message. If the cherry-pick conflicts, resolve it as
for any merge. Open a pull request into `release/<major>.x`, not `main`, with the fix's original
title. Merging it updates the line's release PR.

A bug that exists only on the line, because `main` has since changed that code, gets its fix in
a pull request straight into the line.

### Retiring a Line

When you stop supporting a major, stop merging into its line and say so in that major's docs or
changelog. Leave the branch in place, so later readers can still find it. On GitHub, branch protection
blocks deleting it anyway.

### Projects Generated from a Line

`copier update` moves a generated project to the newest release, across majors. A project that
stays on an older major passes that major's newest tag to `--vcs-ref`; see the
[Stability Policy](../reference/stability-policy.md#updating-across-a-major-version). A template
generated from this one that keeps its own maintenance line updates that line from this
template's line the same way, then releases it.

## Branch Protection

On GitHub, a ruleset in `.github/settings.yml` protects `main` and every `release/*` branch:

- A change lands only through a pull request.
- The PR Validation `tests` check has to pass on the pull request, and the branch has to be up to
  date with its base first.
- Force-pushes and deletion are blocked.
- Repository admins can merge without waiting for the requirements, through the pull request
  only.

On Azure DevOps, branch policies on `main` require a pull request that passes PR
Validation, and Project Administrators can bypass them when completing one; see
[Manual Repo Settings](../reference/manual-repo-settings.md). Add the same policy to each maintenance line.
