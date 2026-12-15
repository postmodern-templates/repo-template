# Integration Test Runbook (GitHub)

Every step of a GitHub integration test run, from setup to cleanup, as the last step before a
release. See [Integration Testing](index.md) for what the run does and why.

Each command block's title says where to run it: this template's clone, or Repo A's or Repo B's
clone, at the **Local clone** path in that repo's entry in the run's summary. Each entry's
**Web** link opens that repo on GitHub.

!!! bug "Checkbox state isn't saved"
    You can tick the boxes as you go, but reloading or leaving the page clears them. Finish the
    list in one sitting.

## Before You Start

- [ ] The GitHub [Prerequisites](../../getting-started/prerequisites.md) are in place for the
  account that will own the test repos, which is this repo's owner unless you pass `--owner`
  below: all four GitHub apps, including the optional ones, each with access to all
  repositories, since the test repos are public with `code_coverage` on; and the GitHub CLI,
  logged in, with Git authentication set up.
- [ ] Give the GitHub CLI the scopes the run and its cleanup need:

    ```sh title="In any directory"
    gh auth refresh -h github.com -s repo,workflow,delete_repo
    ```

- [ ] Set the `CODECOV_TOKEN` environment variable to that account's global Codecov upload
  token, which the run stores as Repo A's secret; a new repo has no per-repo token yet. The
  run requires it, and stops before creating anything without it.

## Running the Test

- [ ] Start the run:

    ```sh title="In this template's clone"
    mise run integration-test-gh
    ```

    To create the repos under another user or organization you can create repos in, add
    `--owner <user-or-org>`.

- [ ] When it finishes, its summary says "all checks passed" for both repos. If a check failed,
  find out why in the run's log directory, which the run prints at its start and end:
  `.cache/integration-test/<timestamp>-github/` in this template's clone. Its `run.log` holds
  everything the run printed and every command's output, and each workflow run the script waited
  on has its own log beside it. Fix the cause, clean up (see [Cleaning Up](#cleaning-up)), and
  start again.

## Repo A

A copy at `HEAD`, with `zensical_target: GitHub Pages` and `code_coverage` on. Its docs site is
its homepage, `https://<owner>.github.io/<repo>/`.

### After First Setup

*Automated: a bad PR title fails PR Validation, and branch protection blocks merging it. Each
link in the **Template Setup Checklist** issue opens, and each image README.md embeds loads,
badges included.*

- [ ] Each item in the **Template Setup Checklist** issue applies to a GitHub project.

### Maint (Auto): Monthly Maintenance

*Automated: the run starts each of the workflow's three jobs alone, through its **Job to run**
input. The Copier Update Check job completes and reports no update available, and the Repo
Health Check job completes clean. The Abandoned Dependencies job completes and opens an issue for
`pytest-dev/pytest-runner`, whose `pytest-runner==6.0.1` Repo A's setup merge pinned in
`requirements.txt`; its repository is archived. On a branch whose README.md adds a link to
`https://httpbin.org/status/404`, the Repo Health Check job fails, and its **Check for Broken
Links** step names that link.*

Nothing left to check for Repo A.

### Maint (Auto): Renovate

On GitHub, Renovate runs as the [Renovate GitHub App](https://github.com/apps/renovate), outside
this repo's CI, so there's nothing to dispatch.

*Automated: Repo A's setup merge lifted its Renovate schedule and pinned an old typos, an old
`jinja2-shell-extension` in copier's `with` list, a vulnerable `jinja2==2.11.2`, and an
abandoned `pytest-runner`. Renovate then opens a **Dependency Dashboard** issue that lists
`pytest-runner` under **Abandoned Dependencies**, a PR bumping typos, a PR bumping
`jinja2-shell-extension`, and a PR fixing jinja2 whose title ends in `[security]`.*

- [ ] Repo A's **Settings > GitHub Apps** lists Renovate.

### Maint (Auto): Relock mise on Renovate Branches

*Automated: the workflow runs and succeeds on Renovate's typos and `jinja2-shell-extension` PRs.
Only a custom regex manager tracks `jinja2-shell-extension`, so Renovate leaves mise.lock
stale there, and the workflow commits `chore(deps): relock mise tools` to its branch. On each
PR, the PR Validation run on the head commit, started by workflow_dispatch after a relock,
passes and reports the `tests` check the merge requires.*

Nothing left to check for Repo A.

### Maint (Auto): All Contributors

*Automated: README.md's Contributors section credits you for code, maintenance,
documentation, infrastructure, and tests. The run comments `@all-contributors please add @<you>
for ideas` on the **Template Setup Checklist** issue, and the bot opens a PR adding ideas.*

Nothing left to check for Repo A.

### Docs (Auto): Zensical Publish to GitHub Pages

*Automated: after the release, a docs change merged through a PR deploys the site, and the site's
`dev` version (`.../dev/`) shows it. The version selector's `latest` points at the release the
run published, and the site root serves it.*

Nothing left to check for Repo A.

### Test (Auto): PR Validation

*Automated: a bad PR title fails, a failing test suite fails and blocks the merge, and the
**Upload Coverage to Codecov** step uploads the `coverage.xml` that Repo A's setup PR commits,
which Codecov accepts and processes into a report for the `integration-test/setup` branch. The
PR Validation run for Renovate's typos PR passes, runs prek on every file, and skips its **Check
PR Title is a Conventional Commit** step. The runs on Renovate's PRs install mise with
`--locked`.*

Nothing left to check for Repo A.

### Release (Auto): Prepare/Publish Release

*Automated: a docs-only commit releases nothing, a `feat:` commit opens a release PR with the
bumped version in its title, and merging that PR creates a tag and a GitHub Release.*

Nothing left to check for Repo A.

### Release (Auto): Prepare Release PR: Prereleases

*Automated: a manual run with each prerelease label produces a matching tag, the same label at
the same commit is blocked, and a different label at the same commit is allowed.*

Nothing left to check for Repo A.

## Repo B

A copy at the last stable release tag, with `zensical_target: docs-site Directory in Repo` and
`code_coverage` off. It stays at that tag until you update it.

### Before Updating

*Automated, before you update anything: Maint (Auto): Monthly Maintenance's Copier Update
Check job reports no update available on `main`, since Repo B is at the newest release. On the
`integration-test/older-recorded-version` branch, whose answers record the commit just before
that release, it detects the release, and its **Notify if Update is Available** step
succeeds.*

Nothing left to check before updating.

### Running the Update

- [ ] Update on a branch to this template's `HEAD`, the release candidate, pressing Enter at
  each prompt to accept the default:

    ```sh title="In Repo B's clone"
    git switch -C integration-test/copier-update
    mise x -- uvx --refresh --from copier@latest --with jinja2-shell-extension copier update --answers-file .config/copier-answers.yml --skip-answered --trust --vcs-ref=HEAD
    ```

    This is the [upgrade guide](../upgrading-from-0x.md)'s command, not Repo B's
    `copier-update` task: Repo B starts at a 0.x release, whose task runs a Copier older than
    this template's `_min_copier_version`.

- [ ] The update finishes without an error or the warning "mise couldn't update its
  lockfiles", and its lockfiles match the pins it wrote:

    ```sh title="In Repo B's clone"
    MISE_ENV=ci mise lock --check
    ```

- [ ] Commit the update and open its PR:

    ```sh title="In Repo B's clone"
    git add -A
    git commit -m "chore: copier update"
    git push -u origin integration-test/copier-update
    gh pr create --title "chore: copier update" --body "Integration test."
    gh pr merge --squash --auto --delete-branch
    ```

### After Updating

- [ ] Once the update's PR merges, apply its `.github/settings.yml` with gh-settings, as the
  [upgrade guide](../upgrading-from-0x.md) has a 0.x project do, and answer yes when it asks:

    ```sh title="In Repo B's clone"
    git switch main
    git pull
    mise run sync-repo-settings
    ```

    A Repo B copied at a release before gh-settings has none of its settings applied until now,
    so the run shows its settings checks as `[SKIP]`.

- [ ] Verify the update:

    ```sh title="In this template's clone"
    mise run integration-test-verify-update-gh
    ```

    It finds the newest run's Repo B from its local clone. It checks that the update brought in
    current content, left no conflict markers, and applied `.github/settings.yml`, and that
    `Test (Auto): PR Validation` triggers and passes on a new PR. Every check prints `[PASS]`.

## Cleaning Up

- [ ] Delete the test repos, and confirm when it asks:

    ```sh title="In this template's clone"
    mise run integration-test-cleanup-gh
    ```

    It deletes every integration-test repo under this repo's owner, and their local clones,
    including any left by a run that stopped partway. If the run used `--owner`, add the same
    `--owner <user-or-org>` here.
