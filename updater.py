"""Git release checks and standalone Kabal update process."""
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VERSION = (ROOT / "VERSION").read_text(encoding="ascii").strip()
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class UpdateError(Exception):
    pass


@dataclass(frozen=True)
class Update:
    previous: str
    target: str
    version: str
    notes: str = ""


def git(repo, *args):
    try:
        result = subprocess.run(
            ["git", *args], cwd=repo, stdin=subprocess.DEVNULL, capture_output=True,
            encoding="utf-8", errors="replace", timeout=60, creationflags=HIDDEN,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"},
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise UpdateError(f"Could not run Git: {exc}") from exc
    if result.returncode:
        raise UpdateError(result.stderr.strip() or "Git could not complete the update.")
    return result.stdout.strip()


def release_head(repo):
    if not (repo / ".git").exists():
        raise UpdateError("Updates require a Git clone of the release branch.")
    if (git(repo, "branch", "--show-current") != "release" or
            git(repo, "rev-parse", "--abbrev-ref", "@{upstream}") != "origin/release"):
        raise UpdateError("Updates are available only on release tracking origin/release.")
    return git(repo, "rev-parse", "HEAD")


def version_at(repo, commit):
    version = git(repo, "show", f"{commit}:VERSION")
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", version):
        raise UpdateError("Expected a stable release version such as 1.0.0.")
    return version


def check(repo):
    previous = release_head(repo)
    git(repo, "fetch", "--no-tags", "origin", "refs/heads/release:refs/remotes/origin/release")
    target = git(repo, "rev-parse", "refs/remotes/origin/release")
    if previous == target:
        return None
    if git(repo, "merge-base", previous, target) != previous:
        raise UpdateError("Local and remote releases have diverged. No changes made.")
    version = version_at(repo, target)
    current = version_at(repo, previous)
    if tuple(map(int, version.split("."))) <= tuple(map(int, current.split("."))):
        raise UpdateError("The release branch does not contain a newer version.")
    tag = f"refs/tags/v{version}"
    git(repo, "fetch", "--no-tags", "origin", f"{tag}:{tag}")
    if git(repo, "rev-parse", tag + "^{commit}") != target:
        raise UpdateError("The release tag does not match the release branch.")
    notes = git(repo, "log", "-8", "--format=%s", f"{previous}..{target}")
    return Update(previous, target, version, notes)


def ready(repo, expected):
    if release_head(repo) != expected:
        raise UpdateError("The installed commit changed. Check for updates again.")
    if git(repo, "status", "--porcelain", "--untracked-files=normal", "--ignore-submodules=none"):
        raise UpdateError("Local changes found. Commit or move them before updating. Keep drawings outside the app folder.")


def install(repo, update):
    ready(repo, update.previous)
    git(repo, "update-ref", "refs/kabal/previous", update.previous)
    git(repo, "merge", "--ff-only", "--no-overwrite-ignore", update.target)


def launch(update):
    # EOF on this pipe tells the helper the editor process has closed.
    process = subprocess.Popen(
        [sys.executable, str(ROOT / "updater.py"), update.previous, update.target, update.version],
        cwd=ROOT, stdin=subprocess.PIPE, creationflags=HIDDEN,
    )
    return process


def restart():
    return subprocess.Popen([sys.executable, str(ROOT / "Cable Drawing Studio.pyw")], cwd=ROOT)


def main():
    update = Update(*sys.argv[1:])
    sys.stdin.buffer.read()
    try:
        install(ROOT, update)
        try:
            code = restart().wait(timeout=8)
        except subprocess.TimeoutExpired:
            return
        if code:
            raise OSError("The updated editor exited during startup.")
    except (UpdateError, OSError) as exc:
        from tkinter import messagebox
        if isinstance(exc, OSError):
            try:
                ready(ROOT, update.target)
                git(ROOT, "reset", "--keep", update.previous)
            except UpdateError as rollback:
                messagebox.showerror("Kabal", f"{exc}\nCould not restore the previous version: {rollback}")
                return
        messagebox.showerror("Kabal update failed", str(exc))
        try:
            restart()
        except OSError as error:
            messagebox.showerror("Kabal", str(error))


if __name__ == "__main__":
    main()
