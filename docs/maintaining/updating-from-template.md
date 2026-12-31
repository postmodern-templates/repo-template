# Updating from the Parent Template

This project was generated from the [Postmodern Repo Template](https://github.com/postmodern-templates/repo-template)
[Copier](https://copier.readthedocs.io/) template. On the 1st of each month, the Monthly Maintenance
workflow/pipeline's Copier Update Check job checks for a new template release and sends a notification to
`APPRISE_URL` when one is available; see [Secrets and Tokens](../reference/token-permissions.md#apprise_url).
The notification lists the newest release in your current major version separately from a new
major version, which can break the project. A project that answers no to `template_update_alerts` has no such job.

To pull in its latest changes:

1. Start from a clean working tree on a new branch; Copier won't update over uncommitted
   changes.
1. If the update crosses a major version, read that release's **Breaking Changes** in the
   template's changelog first; see its [Stability Policy](https://postmodern-templates.github.io/repo-template/latest/reference/stability-policy/).
1. Run `mise run copier-update`. It reuses your recorded answers and asks only the questions
   added since your last update. It moves to the template's newest release, across major
   versions; add `--within-major` to move to the newest release in the major you're on
   instead, which is the default on a
   [maintenance line](branching.md#updating-a-line-from-the-parent-template).
1. Resolve any conflicts where your own edits overlap a template change; see
   [Resolving Conflicts](#resolving-conflicts).
1. Review the new files in `.changeset/`, one per relevant upstream change, and delete the
   ones that don't apply to your project. Each links to the upstream PR it came from.
1. Commit and open a pull request as usual. The remaining changesets go into your
   [next release](releasing.md) with your own commits.
1. On GitHub, if the update changed `.github/settings.yml`, run
   `mise run sync-repo-settings` once the pull request has merged to `main`; the update's
   closing message says when it did. Applying the file needs admin access to the repo; see
   [Manual Repo Settings](../reference/manual-repo-settings.md).
1. On Azure DevOps, if the update renamed or removed files under `.azurepipelines/`,
   update the pipeline registrations to match once the pull request has merged to `main`:
   Copier changes only files. Edit a renamed pipeline's YAML path in Azure DevOps instead of
   recreating it, which would lose its run history and variables. Wait for the merge, since
   Azure DevOps reads pipeline YAML from `main`.

## Private Parent Templates

When the parent template's repo is private (its `project_visibility` is Private), the Copier
Update Check job signs in to read it. CI can read a private parent only from a project on
its platform (on Azure DevOps, in its organization), so Copier rejects
`template_update_alerts` everywhere else.

`mise run copier-update` runs as you, so it needs only your own access to the parent.

=== "GitHub"

    GitHub's built-in `GITHUB_TOKEN` reads only the project's own repo, so the job signs in as
    a GitHub App. The app belongs to the parent template's owner, so one app serves projects
    under any owner.

    1. Under the parent template's owner, create a GitHub App (**Settings > Developer
       settings > GitHub Apps > New GitHub App**) with the webhook off and one repository
       permission: **Contents: Read-only**.
    1. Install the app on the parent template's owner, with access to the parent template's
       repo only.
    1. In the app's settings, note its **Client ID**, and generate a private key.
    1. Store the client ID as `PARENT_TEMPLATE_APP_CLIENT_ID` and the private key's contents
       as `PARENT_TEMPLATE_APP_PRIVATE_KEY`, as
       [Secret Management](../secret-management/index.md) describes. For GitHub Actions
       secrets, `gh secret set` prompts for one line, so set the key from its file
       instead. Name the file, then, in the project's clone, set the secret from it:

        === "Bash/Zsh/etc"

            ```bash
            KEY_FILE=<path to the downloaded .pem file>
            ```

            ```bash
            gh secret set PARENT_TEMPLATE_APP_PRIVATE_KEY < "$KEY_FILE"
            ```

        === "PowerShell"

            ```powershell
            $KEY_FILE = "<path to the downloaded .pem file>"
            ```

            ```powershell
            Get-Content -Raw $KEY_FILE | gh secret set PARENT_TEMPLATE_APP_PRIVATE_KEY
            ```

=== "Azure DevOps"

    Monthly Maintenance names the parent template's repo as a pipeline resource, so the job's
    own token can read it while **Protect access to repositories in YAML pipelines** is on.

    1. If the parent template is in another project, give the job's build identity read
       access to it:
        1. Find the identity. Check **Limit job authorization scope to current project for
           non-release pipelines** under **Organization settings > Pipelines > Settings**,
           then under this project's **Project settings > Pipelines > Settings**. If either
           is on, the job runs as `<project> Build Service (<organization>)`, named for this
           project; if both are off, it runs as
           `Project Collection Build Service (<organization>)`.
        1. In the parent's project, under **Project settings > Permissions**, create a
           group, add the identity to it, and allow the group **View project-level
           information**.
        1. In the parent's project, under **Project settings > Repositories**, select the
           parent template's repo, add the identity on its **Security** tab, and allow
           **Read**.

        Until the identity can read the repo, the Copier Update Check's **Check for
        Template Updates** step fails with `TF401019: The Git repository with name or
        identifier <repo> does not exist or you do not have permissions`.

    1. Run Monthly Maintenance by hand once. The run waits for permission to use the parent
       template's repo: open it, choose **View** on the permission prompt, then **Permit**.
       Scheduled runs wait the same way until someone permits it.

## Resolving Conflicts

An update merges three versions of each file: the template at your last update, the template
at the new release, and your project. Your own edits survive it. Where you and the template
both changed the same or adjacent lines, Copier writes both versions into the file between
conflict markers, as `git merge` does: your project's lines follow a `<<<<<<< before updating`
line, then a `=======` line, then the new template's lines, ending at `>>>>>>> after updating`.
Between your lines and the `=======`, a `||||||| last update` line starts the template's lines
at your last update, so you can see what each side changed. `mise run copier-update` adds that
section unless you've set Git's `merge.conflictStyle` yourself or your Git is older than 2.35.

To resolve the update's conflicts:

1. Run `git status`. Copier marks each conflicted file unmerged, so it's listed under
   **Unmerged paths**.
1. In each file, replace everything from `<<<<<<<` to `>>>>>>>` with the lines the project
   should have. That's usually neither side whole: keep your customization, and take the
   template's fix or new setting with it.
1. Run `git add <file>` to mark it resolved. The commit hook's `check-merge-conflict` rejects a
   commit that still has a marker in it.
1. If `mise.toml` or `mise.ci.toml` had a conflict, run `mise run lock` after resolving it,
   and commit the lockfiles with the update.

In a template, a parent change can conflict in two copies of a file: the rendered one at the
root, and the unrendered one under `template/` that your projects get. Resolve each copy on its
own terms; your `template/` copy keeps your template's additions, which the root copy never
has. In a `.jinja` file, keep the Jinja conditions around your lines intact.

Then run the [render-validation suite](render-tests.md). A parent release that adds a question
or a choice needs each new value in some `ANSWER_MATRIX` entry in `tests/answer_matrix.py`
(in each copy of the suite). `test_answer_matrix_coverage.py` reports a missing choice, but
not a missing yes/no value.

An update never brings back a template file that you deleted from the project: Copier leaves
it out.

To abandon an update and start over, discard everything it changed:

```sh
git reset --hard
git clean -d -i
```

`git clean -i` lists the untracked files the update added and asks before deleting them.

## Troubleshooting

If `copier update` fails while rendering your project's *old* template version (for example,
because that version depends on something that no longer exists), re-apply the current template
over the project:

1. Copy `.config/copier-answers.yml` to a temporary file outside the repo and delete every key
   that starts with `_` from the copy.
1. Run:

    ```bash
    mise x -- copier copy --trust --overwrite --data-file <temporary-answers-file> https://github.com/postmodern-templates/repo-template .
    ```

1. Unlike `copier update`, this overwrites your own edits. Review every changed file with
   `git diff`, and restore what you'd customized before committing.
