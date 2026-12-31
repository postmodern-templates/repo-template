"""Update this project from its parent template with the newest Copier.

`mise run copier-update` runs this. Like `copier update`, it moves to the parent
template's newest release, across major versions. With `--within-major`, it moves to
the newest release in the parent's current major instead, the one the answers file
records. On a maintenance line (a `release/<major>.x` branch) that's the default, since
a line takes fixes only and a new parent major can break it. An explicit `--vcs-ref`
wins over both. Every other argument passes through to `copier update`.

Copier writes its conflicts in Git's zdiff3 style, which adds the parent's lines at
the last update, unless the user has chosen a conflict style of their own or Git is
older than 2.35.

With `--report`, it updates nothing and prints what an update would bring, for Monthly
Maintenance's Copier Update Check notification: the newest release in the current
major, and a new major separately, since that one can break the project.
"""

import os
import re
import shutil

# S404: drives real CLI tools below; no untrusted input, no shell=True.
import subprocess  # noqa: S404
import sys
from pathlib import Path

ANSWERS_FILE = Path(".config/copier-answers.yml")
# The newest Copier, not the one mise.toml pins: only the template version being updated
# to knows the Copier it needs (_min_copier_version). jinja2-shell-extension, which the
# parent template's copier.yml loads, is unpinned for the same reason. `@latest` and
# --refresh make uvx resolve both afresh instead of reusing a cached environment.
COPIER = (
    "uvx", "--python-preference", "only-system", "--refresh",
    "--from", "copier@latest", "--with", "jinja2-shell-extension", "copier",
)  # fmt: skip
STABLE_TAG = re.compile(r"v?(\d+)\.(\d+)\.(\d+)")
LINE_BRANCH = re.compile(r"release/\d+\.x")
# zdiff3 arrived in Git 2.35; an older Git rejects it.
ZDIFF3_GIT = (2, 35)


def git(*args: str) -> str:
    """Run git and return its stripped output, exiting with its error if it fails.

    Returns:
        The command's standard output.

    """
    result = subprocess.run(  # noqa: S603
        [shutil.which("git") or "git", *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        sys.exit(f"git {' '.join(args)} failed:\n{result.stderr.strip()}")
    return result.stdout.strip()


def answer(text: str, key: str) -> str:
    """Return one top-level value from the answers file's text.

    Returns:
        The value, unquoted, or "" if the key is missing.

    """
    match = re.search(rf"^{re.escape(key)}:\s*(.*?)\s*$", text, re.MULTILINE)
    return match[1].strip("'\"") if match else ""


def git_url(src: str) -> str:
    """Turn a Copier source, such as gh:owner/repo, into a URL git understands.

    Returns:
        The URL or path.

    """
    if src.startswith("gh:"):
        return f"https://github.com/{src.removeprefix('gh:')}.git"
    if src.startswith("gl:"):
        return f"https://gitlab.com/{src.removeprefix('gl:')}.git"
    return src.removeprefix("git+")


def version(tag: str) -> tuple[int, ...]:
    """Return a stable tag's version numbers, such as (1, 4, 2) for v1.4.2.

    Returns:
        The major, minor, and patch numbers.

    """
    return tuple(int(part) for part in STABLE_TAG.fullmatch(tag).groups())


def stable_tags(src: str) -> list[str]:
    """Return the parent template's stable release tags.

    Returns:
        Every `vX.Y.Z` tag on the parent's remote.

    """
    refs = git("ls-remote", "--tags", "--refs", git_url(src)).splitlines()
    tags = (ref.rsplit("refs/tags/", 1)[-1] for ref in refs)
    return [tag for tag in tags if STABLE_TAG.fullmatch(tag)]


def newest_in_major(src: str, major: int) -> str:
    """Return the parent template's newest stable release tag in `major`.

    Returns:
        The tag, such as v1.4.2, or "" if `major` has no stable release.

    """
    in_major = [tag for tag in stable_tags(src) if version(tag)[0] == major]
    return max(in_major, key=version, default="")


def code(command: str) -> str:
    """Return `command` marked up as code, for the notification's HTML body.

    Returns:
        The command in a <code> element.

    """
    return f"<code>{command}</code>"


def report(answers: str) -> str:
    """Describe what an update would bring, for the Copier Update Check notification.

    Returns:
        HTML paragraphs separated by <br><br>, as the notification's body.

    """
    commit = answer(answers, "_commit")
    match = re.match(r"v?(\d+)\.(\d+)\.(\d+)", commit)
    if not match:
        update = code("mise run copier-update")
        return f"Current version is {commit}; update with {update}."
    current = tuple(int(part) for part in match.groups())
    tags = [
        tag
        for tag in stable_tags(answer(answers, "_src_path"))
        if version(tag) > current
    ]
    same = max(
        (t for t in tags if version(t)[0] == current[0]), key=version, default=""
    )
    newer = max(
        (t for t in tags if version(t)[0] > current[0]), key=version, default=""
    )
    lines = [f"Current version is {commit}."]
    if same:
        update = "mise run copier-update" + (" --within-major" if newer else "")
        lines.append(
            f"{same} is the newest {current[0]}.x release; update with {code(update)}."
        )
    elif newer:
        lines.append(f"There's no newer {current[0]}.x release.")
    if newer:
        lines.append(
            f"{newer} is a new major version, which can break this project: read its "
            "Breaking Changes in the template's changelog before updating with "
            f"{code('mise run copier-update')}."
        )
    return "<br><br>".join(lines)


def update_args(args: list[str], branch: str, answers: str) -> list[str]:
    """Return the arguments for `copier update`, with a --vcs-ref when one applies.

    Returns:
        `args` without --within-major, led by the resolved --vcs-ref if any.

    """
    within_major = "--within-major" in args
    args = [arg for arg in args if arg != "--within-major"]
    if any(arg == "--vcs-ref" or arg.startswith("--vcs-ref=") for arg in args):
        return args
    if not within_major and LINE_BRANCH.fullmatch(branch):
        print(f"{branch} is a maintenance line, so this stays on the parent's major.")
        within_major = True
    if not within_major:
        return args
    if "--prereleases" in args:
        sys.exit("--within-major skips prereleases; pass one as --vcs-ref instead.")
    commit = answer(answers, "_commit")
    match = re.match(r"v?(\d+)\.", commit)
    if not match:
        sys.exit(f"Can't tell the parent template's major version from {commit!r}.")
    major = int(match[1])
    tag = newest_in_major(answer(answers, "_src_path"), major)
    if not tag:
        sys.exit(f"The parent template has no {major}.x release.")
    print(f"Updating to {tag}, the parent template's newest {major}.x release.")
    return [f"--vcs-ref={tag}", *args]


def copier_env(
    environ: dict[str, str], git_version: str, conflict_style: str
) -> dict[str, str]:
    """Return Copier's environment, with Git's zdiff3 conflict style added.

    GIT_CONFIG_COUNT and its numbered GIT_CONFIG_KEY_n and GIT_CONFIG_VALUE_n pairs set
    Git config for every git command Copier runs, including the `git merge-file` that
    writes its conflicts, without touching the user's own config.

    Args:
        environ: The environment to extend.
        git_version: `git --version`'s output.
        conflict_style: The user's `merge.conflictStyle`, or "" if unset.

    Returns:
        A copy of `environ`; unchanged if the user set a style or Git predates zdiff3.

    """
    env = dict(environ)
    match = re.search(r"(\d+)\.(\d+)", git_version)
    if conflict_style or not match or tuple(map(int, match.groups())) < ZDIFF3_GIT:
        return env
    count = int(env.get("GIT_CONFIG_COUNT") or 0)
    env[f"GIT_CONFIG_KEY_{count}"] = "merge.conflictStyle"
    env[f"GIT_CONFIG_VALUE_{count}"] = "zdiff3"
    env["GIT_CONFIG_COUNT"] = str(count + 1)
    return env


def main() -> None:
    """Run `copier update` with the arguments update_args() resolves."""
    answers = ANSWERS_FILE.read_text(encoding="utf-8")
    if "--report" in sys.argv[1:]:
        print(report(answers))
        return
    branch = git("branch", "--show-current")
    command = [
        *COPIER,
        "update",
        "--answers-file",
        str(ANSWERS_FILE),
        "--skip-answered",
        "--trust",
        *update_args(sys.argv[1:], branch, answers),
    ]
    # `git config --get` exits 1 when the key is unset, so this can't use git().
    style = subprocess.run(  # noqa: S603
        [shutil.which("git") or "git", "config", "--get", "merge.conflictStyle"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    env = copier_env(dict(os.environ), git("--version"), style)
    executable = shutil.which(command[0]) or command[0]
    sys.exit(
        subprocess.run([executable, *command[1:]], check=False, env=env).returncode  # noqa: S603
    )


if __name__ == "__main__":
    main()
