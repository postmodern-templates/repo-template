"""Render this template across a boundary answer matrix and validate the output.

Generic by design: every check works on whatever was rendered (globbing for file types,
looking for known top-level files) instead of hardcoding this repo's docs or question
values. answer_matrix.py holds the repo-specific part, which a child template edits
along with its own copier.yml.
"""

import json
import operator
import re
import shutil
import sys
import tomllib
from pathlib import Path

import pytest
import yaml
from conftest import (
    IS_LEAF,
    LINE_RELEASE_TAG,
    NEXT_MAJOR_TAG,
    OFFERS_AZDO,
    PRERELEASE_TAG,
    RELEASE_FILES,
    RELEASE_TAG,
    RENDERABLE_ANSWERS,
    _answer_text,
    _assemble_update_scratch_repo,
    _azdo_mentions,
    _folded_template,
    _git,
    _git_commit_all,
    _git_init_repo,
    _render,
    _run,
    _update_inputs_changed,
    rendered_params,
)

# VS Code parses these specific files as JSONC (comments and trailing commas allowed),
# never as strict JSON; see
# https://code.visualstudio.com/docs/languages/json#_json-with-comments.
_VSCODE_JSONC_FILES = {
    "settings.json",
    "extensions.json",
    "launch.json",
    "tasks.json",
    "keybindings.json",
}


def _check_structured_files(root: Path) -> list[str]:
    """Parse every TOML/JSON/YAML file in the render.

    Returns:
        One error string per file that failed to parse.

    """
    errors = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        try:
            if path.suffix == ".toml":
                tomllib.load(path.open("rb"))
            elif path.suffix == ".json":
                if path.parent.name == ".vscode" and path.name in _VSCODE_JSONC_FILES:
                    continue
                json.load(path.open(encoding="utf-8"))
            elif path.suffix in (".yml", ".yaml"):
                list(yaml.safe_load_all(path.open(encoding="utf-8")))
        except Exception as exc:  # Collects every error, not just the first.
            errors.append(f"{rel}: {exc}")
    return errors


def _check_arbitre(root: Path) -> list[str]:
    workflows = root / ".github" / "workflows"
    if not workflows.is_dir():
        return []
    # arbitre's zero-arg mode auto-finds .github/workflows by walking up to a git
    # repo root, which a bare rendered tmp dir isn't; passing files sidesteps that.
    files = [str(p) for p in workflows.glob("*.yml")] + [
        str(p) for p in workflows.glob("*.yaml")
    ]
    result = _run(["arbitre", *files], cwd=root)
    if result.returncode != 0:
        return [result.stdout.strip() or result.stderr.strip()]
    return []


def _check_tombi(root: Path) -> list[str]:
    # mise writes .mise/locks/, which the render's prek.toml excludes from its hooks.
    toml_files = [
        p
        for p in root.rglob("*.toml")
        if not p.relative_to(root).as_posix().startswith(".mise/locks/")
    ]
    if not toml_files:
        return []
    files = [str(p) for p in toml_files]
    errors = []
    # The tombi-format hook rewrites what `--check` flags, which fails the commit.
    for command in (["tombi", "lint"], ["tombi", "format", "--check", "--diff"]):
        result = _run([*command, *files], cwd=root)
        if result.returncode != 0:
            errors.append(result.stdout.strip() or result.stderr.strip())
    return errors


def _check_gh_infra(root: Path) -> list[str]:
    settings = root / ".github" / "settings.yml"
    if not settings.is_file():
        return []
    # The version the rendered project pins, run through `mise x`: this repo's own
    # mise.toml may not pin gh-infra yet.
    tools = tomllib.loads((root / "mise.toml").read_text(encoding="utf-8"))["tools"]
    version = tools.get("github:babarot/gh-infra")
    if not version:
        return ["mise.toml doesn't pin gh-infra, which applies .github/settings.yml"]
    result = _run(
        [
            "mise",
            "x",
            f"github:babarot/gh-infra@{version}",
            "--",
            "gh-infra",
            "validate",
            "--fail-on-unknown",
            str(settings),
        ],
        cwd=root,
    )
    if result.returncode != 0:
        return [result.stdout.strip() or result.stderr.strip()]
    return []


def _check_rumdl(root: Path) -> list[str]:
    result = _run(["rumdl", "check", "--no-cache", "."], cwd=root)
    if result.returncode != 0:
        return [result.stdout.strip() or result.stderr.strip()]
    return []


def _check_zensical_build(root: Path) -> list[str]:
    if not (root / "zensical.toml").is_file():
        return []
    result = _run(["zensical", "build"], cwd=root)
    output = (
        result.stdout + result.stderr
    )  # zensical prints "No issues found" to stderr
    if result.returncode != 0 or "No issues found" not in output:
        return [output.strip()]
    return []


def _check_lychee(root: Path) -> list[str]:
    # Excludes docs-site, like prek.toml's lychee hook: without a server, the built
    # HTML's root-relative links ("/assets/...") resolve against the filesystem root
    # and fail for reasons unrelated to the Markdown source.
    result = _run(
        ["lychee", "--no-progress", "--offline", "--exclude-path", "docs-site", "."],
        cwd=root,
    )
    if result.returncode != 0:
        return [result.stdout.strip() or result.stderr.strip()]
    return []


def _check_all(root: Path, *, zensical: bool = True) -> list[str]:
    """Run every structural check against a rendered project.

    `zensical` can be skipped: `test_update_from_last_tag` renders the same combination
    `test_render_combination` already builds docs for, only through `copier update`, so
    rebuilding the docs there would recheck unchanged content.

    Returns:
        All collected error strings, each prefixed by which check produced it.

    """
    errors = []
    errors += [f"[structured-files] {e}" for e in _check_structured_files(root)]
    errors += [f"[arbitre] {e}" for e in _check_arbitre(root)]
    errors += [f"[tombi] {e}" for e in _check_tombi(root)]
    errors += [f"[rumdl] {e}" for e in _check_rumdl(root)]
    errors += [f"[gh-infra] {e}" for e in _check_gh_infra(root)]
    if zensical:
        errors += [f"[zensical] {e}" for e in _check_zensical_build(root)]
    errors += [f"[lychee] {e}" for e in _check_lychee(root)]
    return errors


@pytest.mark.parametrize("answers", rendered_params())
def test_render_combination(rendered, tmp_path, answers):
    """Render one answer_matrix.py combination and run every structural check on it."""
    # The docs build writes docs-site/, so it runs on a copy of the shared render.
    dest = tmp_path / "out"
    shutil.copytree(rendered, dest)
    errors = _check_all(dest)
    assert not errors, "\n\n".join(errors)


@pytest.mark.parametrize(
    "answers", rendered_params(lambda entry: entry["project_visibility"] == "Public")
)
def test_author_prestaged_as_contributor(rendered, answers):
    """Credit the author in `.all-contributorsrc` and the README on a fresh copy.

    The entry holds every type all-contributors-auto-action detects from the author's
    own PRs and merges, so the action never opens a PR to credit the author piecemeal.
    """
    config = json.loads((rendered / ".all-contributorsrc").read_text(encoding="utf-8"))
    (author,) = config["contributors"]
    login = answers["github_username"]
    assert author["login"] == login, author
    assert author["name"] == answers["author_name"], author
    # Each type's title, as the README's Contributors table shows it.
    expected = {
        "code": "Code",
        "doc": "Documentation",
        "infra": "Infrastructure (Hosting, Build-Tools, etc)",
        "maintenance": "Maintenance",
        "test": "Tests",
    }
    assert set(author["contributions"]) == expected.keys(), author

    readme = (rendered / "README.md").read_text(encoding="utf-8")
    assert f'<a href="https://github.com/{login}">' in readme
    for title in expected.values():
        assert f'title="{title}"' in readme, title


@pytest.mark.parametrize("answers", RENDERABLE_ANSWERS, ids=operator.itemgetter("id"))
def test_update_from_last_tag(update_source, tmp_path, answers):
    """Copy at this repo's last tag, update to current, and re-run every check.

    A fresh `copier copy` never exercises logic gated on `_copier_operation == 'update'`
    or on `project_initialized`, such as the `ask:` conditions that keep setup-only
    questions from prompting and `current_knope_version`. Migrations run only on update
    too, so this also checks that they did their job instead of only warning.
    """
    source, old_tag = update_source
    dest = tmp_path / "out"

    # The copy at the last release uses that release's question set, so an answer it
    # doesn't accept yet (a newly added or renamed choice value) would fail here. An
    # entry's `_old_tag_overrides` swaps in a value that release does accept, and the
    # update below passes the entry's real value back in.
    overrides = answers.get("_old_tag_overrides", {})
    _render(source, dest, {**answers, **overrides}, vcs_ref=old_tag)

    _git_init_repo(dest)
    _git_commit_all(dest, "initial render")
    # The All Contributors bot owns this file once a project exists, so the author
    # entry a copy writes must never reach an existing project through an update.
    contributors_rc = dest / ".all-contributorsrc"
    rc_before = contributors_rc.read_bytes() if contributors_rc.exists() else None

    # A key only the old copy needs (such as `lifecycle`, which the current template
    # doesn't ask a project that doesn't release) has no real value to pass back.
    real_values = [
        arg
        for key in overrides
        if key in answers
        for arg in ("-d", f"{key}={_answer_text(answers[key])}")
    ]
    result = _run(
        [
            "copier",
            "update",
            "--trust",
            "--defaults",
            "--skip-tasks",
            "--vcs-ref=HEAD",
            "-a",
            ".config/copier-answers.yml",
            *real_values,
        ],
        cwd=dest,
    )
    assert result.returncode == 0, (
        f"copier update failed:\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    )

    output = result.stdout + result.stderr
    # A migration that can't do its job warns instead of failing the update.
    warnings = [line for line in output.splitlines() if line.startswith("Warning:")]
    assert not warnings, "\n".join(warnings)
    if rc_before is not None:
        assert contributors_rc.read_bytes() == rc_before
    if not answers.get("releases", True):
        # The update removed the release tooling the old copy had.
        leftovers = [path for path in RELEASE_FILES if (dest / path).exists()]
        assert not leftovers, leftovers
    else:
        # The source's HEAD commit is a `feat:`, so the changeset migration writes one.
        assert list((dest / ".changeset").glob("template-update-*.md")), output
    if answers.get("lifecycle") == "Stable":
        # current_knope_version reads the destination's version file, still 0.0.0,
        # so _message_after_update pins the first release to 1.0.0.
        override = json.loads(
            (dest / ".config/knope-release-override.json").read_text(encoding="utf-8")
        )
        assert override["version"] == "1.0.0", override

    errors = _check_all(dest, zensical=False)
    assert not errors, "\n\n".join(errors)


def _write(root: Path, rel: str, text: str) -> None:
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(text, encoding="utf-8", newline="\n")


@pytest.mark.parametrize(
    ("edit", "changed"),
    [
        ({"CHANGELOG.md": "v1.0.1", ".config/knope-current-version.json": "1"}, False),
        ({"docs/index.md": "new docs page"}, False),
        ({"template/README.md.jinja": "edited"}, True),
        ({"template/new.txt": "untracked"}, True),
        ({"copier.yml": "edited"}, True),
        ({"knope.toml": "edited"}, True),
        ({"mise.toml": "edited"}, True),
        ({"tests/test_example.py": "edited"}, True),
        ({"tests/test_new.py": "untracked"}, True),
    ],
    ids=[
        "release-bookkeeping",
        "docs",
        "template-edit",
        "template-new-file",
        "copier-yml",
        "knope-toml",
        "mise-toml",
        "tests-edit",
        "tests-new-file",
    ],
)
def test_update_inputs_changed(tmp_path, edit, changed):
    """`update_source` skips the update-path tests only when no input has changed.

    Each case edits a tagged repo without committing, as a PR's checkout or a local
    run has it, and builds the scratch source the fixture does.
    """
    repo = tmp_path / "repo"
    _git_init_repo(repo)
    for rel in (
        "template/README.md.jinja",
        "copier.yml",
        "knope.toml",
        "mise.toml",
        ".config/knope-current-version.json",
        "CHANGELOG.md",
        "docs/index.md",
        "tests/test_example.py",
    ):
        _write(repo, rel, "original")
    _git_commit_all(repo, "feat: first release")
    _git(["tag", "v1.0.0"], repo)

    for rel, text in edit.items():
        _write(repo, rel, text)
    scratch = tmp_path / "scratch"
    _assemble_update_scratch_repo(repo, "v1.0.0", scratch)
    result = _update_inputs_changed(repo, "v1.0.0", scratch, repo / "tests")
    assert result == changed


def test_update_from_prerelease(prerelease_source, tmp_path):
    """Copy at a prerelease, then update with no `--vcs-ref`, as `copier-update` does.

    Copier skips prerelease tags when it picks the latest version, so the update lands
    on the release. The changeset migration then lists only the change made after the
    prerelease: the project already has the one the prerelease shipped.
    """
    dest = tmp_path / "out"
    answers = next(entry for entry in RENDERABLE_ANSWERS if entry.get("releases", True))
    _render(prerelease_source, dest, answers, vcs_ref=PRERELEASE_TAG)
    _git_init_repo(dest)
    _git_commit_all(dest, "initial render")

    result = _run(
        [
            "copier",
            "update",
            "--trust",
            "--defaults",
            "--skip-tasks",
            "-a",
            ".config/copier-answers.yml",
        ],
        cwd=dest,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, f"copier update failed:\n{output}"

    answers_file = (dest / ".config/copier-answers.yml").read_text(encoding="utf-8")
    assert f"\n_commit: {RELEASE_TAG}\n" in answers_file, answers_file
    changesets = [
        path.read_text(encoding="utf-8")
        for path in (dest / ".changeset").glob("template-update-*.md")
    ]
    assert len(changesets) == 1, output
    assert "change after the prerelease" in changesets[0], changesets


def test_update_reminds_to_sync_settings(prerelease_source, tmp_path):
    """Print the sync-repo-settings reminder only when an update changes settings.yml.

    A copy of the prerelease source gains two releases: one whose commit changes no
    render, and one that edits settings.yml.jinja. Updating to each in turn shows the
    reminder after the second only.
    """
    source = tmp_path / "source"
    # Not `git clone`, which would leave out _git_init_repo's commit identity.
    _git_init_repo(source)
    _git(["pull", "--quiet", "--tags", str(prerelease_source), "HEAD"], source)
    (source / "unrendered.txt").write_text("no render change", encoding="utf-8")
    _git_commit_all(source, "chore: change no render")
    _git(["tag", "v1.0.2"], source)
    settings = next((source / "template").glob("*.github*/settings.yml.jinja"))
    with settings.open("a", encoding="utf-8", newline="\n") as f:
        f.write("# A change for the update to deliver.\n")
    _git_commit_all(source, "feat: change settings.yml")
    _git(["tag", "v1.0.3"], source)

    dest = tmp_path / "out"
    answers = next(
        entry
        for entry in RENDERABLE_ANSWERS
        if entry.get("developer_platform") == "GitHub"
    )
    _render(source, dest, answers, vcs_ref=RELEASE_TAG)
    _git_init_repo(dest)
    _git_commit_all(dest, "initial render")

    reminder = "run `mise run\nsync-repo-settings`"
    for tag, expected in (("v1.0.2", False), ("v1.0.3", True)):
        result = _run(
            [
                "copier",
                "update",
                "--trust",
                "--defaults",
                "--skip-tasks",
                "--vcs-ref",
                tag,
                "-a",
                ".config/copier-answers.yml",
            ],
            cwd=dest,
        )
        output = result.stdout + result.stderr
        assert result.returncode == 0, f"copier update failed:\n{output}"
        assert (reminder in output) == expected, f"{tag}:\n{output}"
        _git_commit_all(dest, f"update to {tag}")


@pytest.mark.skipif(
    IS_LEAF or not OFFERS_AZDO,
    reason="Only a template that offers both platforms has children that fold later.",
)
@pytest.mark.parametrize(
    ("extensible", "offers_azdo", "renamed"),
    [
        (False, True, "{% if is_standard %}src{% endif %}/.keep"),
        (
            True,
            False,
            "{% if using_github %}.github{% endif %}/workflows/"
            "maint-auto-monthlymaintenance.yml.jinja",
        ),
    ],
    ids=["leaf", "github-only"],
)
def test_first_fold_removes_renamed_files(
    prerelease_source, tmp_path, extensible, offers_azdo, renamed
):
    """Update a Template child to a leaf or GitHub-only across a parent rename.

    The child's template/ still has the gates in its paths until the update folds
    them, and copy-template-files removes each file the parent deleted under its
    folded name. Folding first leaves no stale copy of the renamed file, so the
    child's template/ matches a folded copy of the parent's.
    """
    source = tmp_path / "source"
    # Not `git clone`, which would leave out _git_init_repo's commit identity.
    _git_init_repo(source)
    _git(["pull", "--quiet", "--tags", str(prerelease_source), "HEAD"], source)
    old = source / "template" / renamed
    old.rename(old.with_name("renamed-" + old.name))
    _git_commit_all(source, "feat: rename a file")
    _git(["tag", "v1.0.2"], source)

    child = tmp_path / "child"
    answers = _first_entry(project_type="Template", developer_platform="GitHub")
    args = ["copier", "copy", "--trust", "--defaults", f"--vcs-ref={RELEASE_TAG}"]
    for key, value in answers.items():
        if key not in ("id", "_old_tag_overrides"):
            args.extend(["-d", f"{key}={_answer_text(value)}"])
    result = _run([*args, str(source), str(child)])
    assert result.returncode == 0, result.stdout + result.stderr
    _git_init_repo(child)
    _git_commit_all(child, "initial copy")

    result = _run(
        [
            "copier",
            "update",
            "--trust",
            "--defaults",
            "--vcs-ref=v1.0.2",
            "-d",
            f"extensible_template={extensible}",
            "-d",
            f"template_offers_azdo={offers_azdo}",
            "-a",
            ".config/copier-answers.yml",
        ],
        cwd=child,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    expected = tmp_path / "folded-template"
    _folded_template(
        source / "template",
        expected,
        leaf=not extensible,
        github_only=not offers_azdo,
    )
    assert _files(child / "template") == _files(expected)


def test_update_from_own_history(prerelease_source, tmp_path):
    """Update a project whose history has the source's commits, as a template's own is.

    The project's changelog already lists those commits, so the changeset migration
    writes none.
    """
    dest = tmp_path / "out"
    answers = next(entry for entry in RENDERABLE_ANSWERS if entry.get("releases", True))
    _render(prerelease_source, dest, answers, vcs_ref=PRERELEASE_TAG)
    _git_init_repo(dest)
    _git_commit_all(dest, "initial render")
    _git(["fetch", "--quiet", "--no-tags", str(prerelease_source), "HEAD"], dest)

    result = _run(
        [
            "copier",
            "update",
            "--trust",
            "--defaults",
            "--skip-tasks",
            "-a",
            ".config/copier-answers.yml",
        ],
        cwd=dest,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, f"copier update failed:\n{output}"

    answers_file = (dest / ".config/copier-answers.yml").read_text(encoding="utf-8")
    assert f"\n_commit: {RELEASE_TAG}\n" in answers_file, answers_file
    assert not list((dest / ".changeset").glob("template-update-*.md")), output


def test_update_from_release_line(release_lines_source, tmp_path):
    """Copy at a maintenance line's release, then update to main's newer major.

    The line's release isn't an ancestor of main's, so the changeset migration
    counts from the release both share, where the line branched off. The changesets
    list main's changes since then, less the fix the line already backported, and
    nothing from before the line.
    """
    dest = tmp_path / "out"
    answers = next(entry for entry in RENDERABLE_ANSWERS if entry.get("releases", True))
    _render(release_lines_source, dest, answers, vcs_ref=LINE_RELEASE_TAG)
    _git_init_repo(dest)
    _git_commit_all(dest, "initial render")

    result = _run(
        [
            "copier",
            "update",
            "--trust",
            "--defaults",
            "--skip-tasks",
            "-a",
            ".config/copier-answers.yml",
        ],
        cwd=dest,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, f"copier update failed:\n{output}"

    answers_file = (dest / ".config/copier-answers.yml").read_text(encoding="utf-8")
    assert f"\n_commit: {NEXT_MAJOR_TAG}\n" in answers_file, answers_file
    changesets = " ".join(
        path.read_text(encoding="utf-8")
        for path in (dest / ".changeset").glob("template-update-*.md")
    )
    expected = ("feature only on main", "breaking change on main")
    unexpected = ("fix backported to the line", "change before the line")
    problems = [f"missing {text!r}" for text in expected if text not in changesets]
    problems += [f"has {text!r}" for text in unexpected if text in changesets]
    assert not problems, f"{problems}\n{changesets}\n{output}"


def _files(root: Path, skip: tuple[str, ...] = ()) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file() and path.relative_to(root).as_posix() not in skip
    }


@pytest.mark.skipif(IS_LEAF, reason="A leaf template's template/ is already folded.")
@pytest.mark.parametrize(
    "answers", rendered_params(lambda entry: entry["project_type"] == "Standard")
)
def test_leaf_fold_keeps_output(rendered, template_source, tmp_path, answers):
    """Render a Standard project from a leaf template's folded template/, and compare.

    copy-template-files folds the project-type gates out of a leaf template's copy of
    template/ with fold_gates.py. A leaf's projects are always Standard, so every
    Standard project must render byte for byte the same from the folded copy.
    """
    folded = tmp_path / "folded"
    _folded_template(template_source / "template", folded / "template", leaf=True)
    shutil.copy2(template_source / "copier.yml", folded / "copier.yml")
    _render(folded, tmp_path / "folded-out", answers)
    # The answers file records each source's own path.
    skip = (".config/copier-answers.yml",)
    original = _files(rendered, skip)
    assert _files(tmp_path / "folded-out", skip) == original


@pytest.mark.skipif(IS_LEAF, reason="A leaf template's template/ has no fold script.")
@pytest.mark.parametrize(
    "answers",
    rendered_params(
        lambda entry: (
            entry["project_type"] == "Standard"
            and entry.get("developer_platform", "GitHub") == "GitHub"
        )
    ),
)
def test_github_only_fold_keeps_output(rendered, template_source, tmp_path, answers):
    """Render a GitHub project from a GitHub-only template's template/, and compare.

    copy-template-files folds the platform gates out of the copy of template/ in a
    template with template_offers_azdo false, with fold_gates.py. Its projects are
    always on GitHub, so every GitHub Standard project must render byte for byte the
    same from the folded copy.
    """
    folded = tmp_path / "folded"
    _folded_template(
        template_source / "template", folded / "template", github_only=True
    )
    shutil.copy2(template_source / "copier.yml", folded / "copier.yml")
    _render(folded, tmp_path / "folded-out", answers)
    # The answers file records each source's own path.
    skip = (".config/copier-answers.yml",)
    original = _files(rendered, skip)
    assert _files(tmp_path / "folded-out", skip) == original


# Conditions that mix a gate fold_gates.py folds with other expressions, each with
# the fold flag, the folded condition, and the values of its other names to render.
_MIXED_CONDITIONS = (
    (
        "is_template or email_provider == 'Thundermail'",
        "leaf",
        "email_provider == 'Thundermail'",
        [{"email_provider": "Thundermail"}, {"email_provider": "Other"}],
    ),
    (
        "covers_azdo or not x is defined and y|length > 0",
        "github_only",
        "not x is defined and y|length > 0",
        [{"y": "ab"}, {"x": 1, "y": "ab"}, {"y": ""}],
    ),
    (
        "using_github and (a if b else c) and n % 2 == 0",
        "github_only",
        "(a if b else c) and n % 2 == 0",
        [
            {"a": True, "b": True, "c": False, "n": 2},
            {"a": True, "b": False, "c": False, "n": 2},
            {"a": True, "b": True, "c": False, "n": 3},
        ],
    ),
)


@pytest.mark.skipif(IS_LEAF, reason="A leaf template's template/ has no fold script.")
@pytest.mark.parametrize(
    ("condition", "flag", "folded", "contexts"),
    _MIXED_CONDITIONS,
    ids=[c[0] for c in _MIXED_CONDITIONS],
)
def test_fold_mixed_condition(tmp_path, condition, flag, folded, contexts):
    """Fold a condition that mixes a known gate with a comparison, and render it.

    The part that tests no known gate comes back as Jinja source, and the folded file
    renders as the original does under the fold's known values.
    """
    import jinja2  # Only the fold tests render Jinja in-process.

    source = "{%- if " + condition + " %}\nA\n{%- else %}B{% endif %}\n"
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "page.md.jinja").write_text(source, encoding="utf-8")
    _folded_template(tmp_path / "src", tmp_path / "out", **{flag: True})
    result = (tmp_path / "out" / "page.md.jinja").read_text(encoding="utf-8")
    assert result == source.replace(condition, folded)
    known = {
        "leaf": {"is_template": False, "is_extensible": False, "is_standard": True},
        "github_only": {
            "using_github": True,
            "covers_github": True,
            "using_azdo": False,
            "covers_azdo": False,
        },
    }[flag]
    env = jinja2.Environment()  # noqa: S701 (renders test strings, not HTML)
    for context in contexts:
        expected = env.from_string(source).render(**known, **context)
        assert env.from_string(result).render(**context) == expected


def _first_entry(**match) -> dict:
    return next(
        entry
        for entry in RENDERABLE_ANSWERS
        if all(entry.get(key) == value for key, value in match.items())
    )


@pytest.mark.skipif(IS_LEAF, reason="A leaf template's projects are never templates.")
@pytest.mark.parametrize(
    ("extensible", "offers_azdo"),
    [(True, True), (False, True), (True, False)],
    ids=["extensible", "leaf", "github-only"],
)
def test_nested_template(tagged_source, tmp_path, extensible, offers_azdo):
    """Copy a Template child with its tasks, then copy a project from that child.

    The render tests skip tasks, so they never run `copy-template-files`, the task
    that gives a Template child its own copy of `template/`; without it, the child
    can't be copied from at all. This runs it (repo setup stays off, so nothing
    touches a remote), checks that a no-op `copier update` of the child succeeds,
    and then renders a grandchild from the result. An extensible
    template child gets the parent's whole `template/`. A leaf template child gets it
    without the paths gated on is_template or is_extensible and with the project-type
    gates folded out, its copier.yml has no project-type questions or
    copy-template-files task, and its own copy of this suite passes. A child that
    doesn't offer Azure DevOps gets it with the platform gates folded out, neither its
    copier.yml nor its template/ outside the suite and scripts names Azure DevOps, and
    its own suite passes. Either way,
    changing using_ruff's default in the child's copier.yml gives its projects Ruff.
    """
    source, _ = tagged_source
    child_answers = {
        **_first_entry(project_type="Template", developer_platform="GitHub"),
        "extensible_template": extensible,
        "template_offers_azdo": offers_azdo,
    }
    child = tmp_path / "child"
    args = ["copier", "copy", "--trust", "--defaults", "--vcs-ref=HEAD"]
    for key, value in child_answers.items():
        if key not in ("id", "_old_tag_overrides"):
            args.extend(["-d", f"{key}={value}"])
    result = _run([*args, str(source), str(child)])
    assert result.returncode == 0, (
        f"copier copy failed:\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    )

    # HEAD is past the last tag, so the child records a `git describe` _commit, and
    # the update replays the task at that version first.
    _git_init_repo(child)
    _git_commit_all(child, "initial copy")
    result = _run(
        [
            "copier",
            "update",
            "--trust",
            "--defaults",
            "--skip-answered",
            "--vcs-ref=HEAD",
            "-a",
            ".config/copier-answers.yml",
        ],
        cwd=child,
    )
    assert result.returncode == 0, (
        f"copier update failed:\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    )

    expected = source / "template"
    if not (extensible and offers_azdo):
        expected = tmp_path / "folded-template"
        _folded_template(
            source / "template",
            expected,
            leaf=not extensible,
            github_only=not offers_azdo,
        )
    assert _files(child / "template") == _files(expected)

    # A leaf template's copier.yml drops what only a Template project uses.
    child_questions = yaml.safe_load((child / "copier.yml").read_text(encoding="utf-8"))
    project_type_keys = {
        "project_type",
        "extensible_template",
        "is_standard",
        "is_template",
        "is_extensible",
    }
    present = project_type_keys & child_questions.keys()
    assert present == (project_type_keys if extensible else set()), present
    copies_template = "template_only" in str(child_questions["_tasks"])
    assert copies_template == extensible
    if not offers_azdo:
        platform = child_questions["developer_platform"]
        assert platform == {"type": "str", "default": "GitHub", "when": False}
        assert child_questions["template_offers_azdo"]["default"] is False
        assert "azdo_org" not in child_questions
        assert "az pipelines" not in str(child_questions["_tasks"])
        mentions = _azdo_mentions(child)
        assert not mentions, "\n".join(mentions)

    grandchild = tmp_path / "grandchild"
    _render(child, grandchild, _first_entry(project_type="Standard"))
    errors = _check_all(grandchild, zensical=False)
    assert not errors, "\n\n".join(errors)

    if not (extensible and offers_azdo):
        # The child's own suite, run as its maintainers run it. An extensible child's
        # copy of this test would copy and test a grandchild of its own, and so on.
        result = _run(
            [
                sys.executable,
                "-m",
                "pytest",
                "tests/",
                f"--basetemp={tmp_path / 'suite'}",
                *(
                    ["--deselect", "tests/test_render.py::test_nested_template"]
                    * extensible
                ),
            ],
            cwd=child,
        )
        assert result.returncode == 0, result.stdout[-10000:]

    # A template whose projects are Python turns on Ruff by changing using_ruff's
    # default in its copier.yml; the gates in its template/ follow it.
    assert not (grandchild / ".config" / "ruff.toml").exists()
    copier_yml = child / "copier.yml"
    text = copier_yml.read_text(encoding="utf-8")
    # Leaf: `default: false`. Extensible: a block that tests is_template.
    flipped, count = re.subn(
        r"(using_ruff:\n  type: bool\n  default: )(?:false\n|\|-\n(?:    .*\n)+)",
        r"\1true\n",
        text,
    )
    assert count == 1, count
    copier_yml.write_text(flipped, encoding="utf-8", newline="\n")
    _git_commit_all(child, "lint projects with Ruff")
    python_grandchild = tmp_path / "python-grandchild"
    _render(child, python_grandchild, _first_entry(project_type="Standard"), "HEAD")
    assert (python_grandchild / ".config" / "ruff.toml").is_file()
    mise = tomllib.loads((python_grandchild / "mise.toml").read_text("utf-8"))
    assert "ruff" in mise["tools"]
    prek = (python_grandchild / ".config" / "prek.toml").read_text("utf-8")
    assert 'id = "ruff-check"' in prek
    errors = _check_all(python_grandchild, zensical=False)
    assert not errors, "\n\n".join(errors)
