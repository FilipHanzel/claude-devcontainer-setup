"""Shared code for the host scripts (up, spin_up_claude, check_isolation, protected_paths).

Runs on the HOST only, never in the container. Python 3.10+, standard library only.
The project is found from this file's location: <repo>/.devcontainer/host/devlib.py.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from typing import Literal, NamedTuple, TypedDict, cast

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.realpath(os.path.join(HERE, "..", ".."))
CONFIG_PATH = os.path.join(ROOT, ".devcontainer", "devcontainer.json")
LOCAL = "${localWorkspaceFolder}"
EDITOR_DIRS = (".vscode", ".idea")  # editor config: created if missing, must stay untracked
DEVNULL = subprocess.DEVNULL


# ---------------------------------------------------------------- devcontainer.json schema
# Only the fields these scripts use. total=False: every field is optional in the file.


class BuildConfig(TypedDict, total=False):
    dockerfile: str
    args: dict[str, str]


class MountObject(TypedDict, total=False):
    type: str
    source: str
    target: str
    readonly: bool


class DevcontainerConfig(TypedDict, total=False):
    name: str
    build: BuildConfig
    remoteUser: str
    workspaceFolder: str
    mounts: list[str | MountObject]


class Mount(NamedTuple):
    type: str  # bind | volume | tmpfs
    source: str
    target: str
    readonly: bool


Kind = Literal["hide", "hide-file", "readonly", "unknown"]


class ProtectedPath(NamedTuple):
    kind: Kind  # hide: empty folder · hide-file: empty file · readonly: visible, not writable
    path: str  # relative to the repo root
    readonly: bool  # False is an error (check_isolation reports it)

    def __str__(self) -> str:
        return f"{self.kind} {self.path}" + ("" if self.readonly else " (WRITABLE)")


class ConfigError(Exception):
    """devcontainer.json is missing, unreadable or inconsistent."""


@dataclass(frozen=True)
class Project:
    root: str
    config: DevcontainerConfig
    user: str  # the container user (remoteUser)
    workspace: str  # where the repo is mounted in the container
    protected: list[ProtectedPath]  # every mount inside the workspace


# ---------------------------------------------------------------- loading


def load_jsonc(text: str) -> object:
    """Parse devcontainer.json: JSON plus full-line // comments and trailing commas.

    Comments must be on their own line (`// ...`); a // after code on the same line isn't
    supported. Trailing commas are removed with a simple regex (fine for this file).
    """
    lines = [line for line in text.splitlines() if not line.lstrip().startswith("//")]
    return json.loads(re.sub(r",(\s*[}\]])", r"\1", "\n".join(lines)))


def parse_mount(m: str | MountObject) -> Mount:
    """Parse a mount, given as a Docker --mount string or as an object."""
    if isinstance(m, dict):
        return Mount(m.get("type", "bind"), m.get("source", ""), m.get("target", ""), bool(m.get("readonly", False)))

    kv: dict[str, str] = {}
    readonly = False
    for part in m.split(","):
        part = part.strip()
        if part in ("readonly", "ro"):
            readonly = True
        elif "=" in part:
            key, value = part.split("=", 1)
            kv[key.strip()] = value.strip()
    if kv.get("readonly", kv.get("ro", "")).lower() in ("true", "1"):
        readonly = True
    return Mount(
        kv.get("type", "volume"),
        kv.get("source") or kv.get("src") or "",
        kv.get("target") or kv.get("destination") or kv.get("dst") or "",
        readonly,
    )


def classify(mount: Mount, workspace: str) -> ProtectedPath | None:
    """A ProtectedPath for mounts inside the workspace, None for all others."""
    if not mount.target.startswith(workspace + "/"):
        return None
    rel = os.path.normpath(mount.target[len(workspace) + 1 :])
    kind: Kind
    if mount.type in ("volume", "tmpfs"):
        kind = "hide"
    elif mount.type == "bind" and mount.source == "/dev/null":
        kind = "hide-file"
    elif mount.type == "bind" and mount.source.startswith(LOCAL + "/"):
        kind = "readonly"
    else:
        kind = "unknown"
    return ProtectedPath(kind, rel, mount.readonly)


def load_project() -> Project:
    """Read and validate devcontainer.json. Raises ConfigError."""
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            data = load_jsonc(f.read())
    except (OSError, ValueError) as e:
        raise ConfigError(f"Can't read {CONFIG_PATH}: {e}") from e
    if not isinstance(data, dict):
        raise ConfigError(f"{CONFIG_PATH}: expected a JSON object")
    config = cast(DevcontainerConfig, data)

    user = config.get("remoteUser", "")
    build_user = config.get("build", {}).get("args", {}).get("USERNAME", "")
    if not user or not build_user:
        raise ConfigError(
            f'{CONFIG_PATH}: set the container user in both "remoteUser" and "build" -> "args" -> "USERNAME"'
        )
    if user != build_user:
        raise ConfigError(f'{CONFIG_PATH}: "remoteUser" ({user}) and "USERNAME" ({build_user}) must be the same')

    workspace = config.get("workspaceFolder", "/workspace").rstrip("/")
    protected = [p for m in config.get("mounts", []) if (p := classify(parse_mount(m), workspace)) is not None]
    return Project(ROOT, config, user, workspace, protected)


def load_project_or_exit() -> Project:
    try:
        return load_project()
    except ConfigError as e:
        err(str(e))
        sys.exit(1)


# ---------------------------------------------------------------- host-side preparation


def prepare(project: Project) -> bool:
    """Create missing mount points on the host (initializeCommand). Return True if all OK."""
    ok = True
    for p in project.protected:
        path = os.path.join(project.root, p.path)
        if p.kind == "hide":
            if os.path.isfile(path):
                err(f"protected_paths: {p.path} is a file; hide it with source=/dev/null instead")
                ok = False
            else:
                os.makedirs(path, mode=0o700, exist_ok=True)
        elif p.kind == "hide-file":
            if os.path.isdir(path):
                err(f"protected_paths: {p.path} is a folder; hide it with type=volume instead")
                ok = False
            elif not os.path.exists(path):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                open(path, "a", encoding="utf-8").close()
        elif p.kind == "readonly" and not os.path.exists(path):
            if p.path in EDITOR_DIRS:
                os.makedirs(path, exist_ok=True)
            else:
                err(
                    f"protected_paths: {p.path} doesn't exist. Create it (mkdir or touch) "
                    "or remove its read-only mount from devcontainer.json."
                )
                ok = False
    return ok


# ---------------------------------------------------------------- docker / output


def err(msg: str) -> None:
    print(msg, file=sys.stderr)


def docker_ok() -> bool:
    try:
        return subprocess.run(["docker", "info"], stdout=DEVNULL, stderr=DEVNULL, check=False).returncode == 0
    except FileNotFoundError:
        return False


def container_id(project: Project) -> str | None:
    """ID of this project's running dev container, or None."""
    try:
        out = subprocess.run(
            ["docker", "ps", "-q", "--filter", f"label=devcontainer.local_folder={project.root}"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.split()
    except FileNotFoundError:
        return None
    return out[0] if out else None


def attach(project: Project) -> int:
    """Replace this process with the container's 'claude' tmux session. Returns only on error."""
    cid = container_id(project)
    if not cid:
        err(f"The dev container for {project.root} is not running. Start it with: .devcontainer/host/up")
        return 1
    # fmt: off
    os.execvp(
        "docker",
        [
            "docker", "exec", "-it",
            "-u", project.user,
            "-w", project.workspace,
            cid,
            "tmux", "new-session", "-A", "-s", "claude",
        ],
    )
    # fmt: on


# ---------------------------------------------------------------- isolation check


def _git(project: Project, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", project.root, *args], capture_output=True, text=True, check=False)


def _unprotected_venvs(root: str, hidden: list[str]) -> list[str]:
    """Folders up to 2 levels deep containing pyvenv.cfg, outside the hidden paths."""
    found: list[str] = []
    skip = {os.path.normpath(h) for h in hidden} | {".git", "node_modules"}
    for dirpath, dirnames, filenames in os.walk(root):
        rel = os.path.relpath(dirpath, root)
        depth = 0 if rel == "." else rel.count(os.sep) + 1
        dirnames[:] = (
            []
            if depth >= 2
            else [d for d in dirnames if os.path.normpath(d if rel == "." else os.path.join(rel, d)) not in skip]
        )
        if rel != "." and "pyvenv.cfg" in filenames:
            found.append(rel)
    return sorted(found)


class _Report:
    """Prints PASS/FAIL/WARN lines and remembers whether anything FAILed."""

    def __init__(self) -> None:
        self.ok = True

    def line(self, passed: bool, good: str, bad: str | None = None, *, warn: bool = False) -> None:
        if passed:
            print(f"PASS  {good}")
        else:
            print(f"{'WARN' if warn else 'FAIL'}  {bad or good}")
            self.ok = self.ok and warn


def check_isolation(project: Project) -> bool:
    """Print PASS/FAIL/WARN lines; return True if nothing FAILed."""
    cid = container_id(project)
    if not cid:
        err(f"The dev container for {project.root} is not running.")
        return False
    report = _Report()

    def in_container(desc: str, script: str, *args: str) -> None:
        r = subprocess.run(
            ["docker", "exec", "-u", project.user, cid, "bash", "-c", script, "_", *args],
            stdin=DEVNULL,
            stdout=DEVNULL,
            stderr=DEVNULL,
            check=False,
        )
        report.line(r.returncode == 0, desc)

    print("--- protected paths (from devcontainer.json)")
    hidden: list[str] = []
    readonly: list[str] = []
    for p in project.protected:
        target = f"{project.workspace}/{p.path}"
        if not p.readonly:
            report.line(False, f"{p.path} is mounted WITHOUT readonly (add ,readonly to its mount)")
        elif p.kind == "hide":
            hidden.append(p.path)
            in_container(
                f"{p.path}/ is hidden (empty, read-only)",
                '[ -d "$1" ] && [ -z "$(ls -A "$1")" ] && ! touch "$1/.probe"',
                target,
            )
        elif p.kind == "hide-file":
            hidden.append(p.path)
            in_container(
                f"{p.path} is hidden (empty, read-only)",
                '[ -e "$1" ] && [ -z "$(head -c1 "$1")" ] && ! touch "$1"',
                target,
            )
        elif p.kind == "readonly":
            readonly.append(p.path)
            in_container(
                f"{p.path} is read-only",
                'if [ -d "$1" ]; then ! touch "$1/.probe"; else [ -e "$1" ] && ! touch "$1"; fi',
                target,
            )
        else:
            print(f"WARN  {p.path}: unrecognized mount, not checked")

    print("--- container")
    in_container("no sudo", "! sudo -n true")
    in_container("running as non-root", '[ "$(id -u)" != 0 ]')
    in_container("SSH_AUTH_SOCK is empty", '[ -z "${SSH_AUTH_SOCK:-}" ]')
    # The variable alone proves nothing: an attached editor puts its forwarded agent socket in
    # /tmp. Probe every socket; fail if any answers like an SSH agent (keys, or "no identities").
    in_container(
        "no reachable SSH agent socket",
        """
        for s in $(find / -xdev -type s 2>/dev/null); do
          out=$(SSH_AUTH_SOCK=$s timeout 3 ssh-add -l 2>&1); rc=$?
          if [ $rc -eq 0 ] || echo "$out" | grep -q "has no identities"; then exit 1; fi
        done""",
    )
    in_container("no git credential helper", '[ -z "$(git config --get-all credential.helper)" ]')
    # Editors attached to the container ("Reopen in Container") install their server here and
    # forward your SSH agent, git credentials and display. Fix: up --rebuild.
    in_container(
        "no editor attached to the container",
        '[ ! -e "$HOME/.vscode-server" ] && [ -z "$(ls /tmp/vscode-* 2>/dev/null)" ]',
    )
    # A forwarded display would let anything in the container see or type into your desktop.
    in_container(
        "no display sockets (X11/Wayland)",
        '[ -z "$(find / -xdev -type s \\( -path "/tmp/.X11-unix/*" -o -name "wayland-*" \\) 2>/dev/null)" ]',
    )

    print("--- host repo")
    for rel in hidden:
        if rel.startswith(".git/"):
            continue
        probe = os.path.join(rel, "probe") if os.path.isdir(os.path.join(project.root, rel)) else rel
        report.line(
            _git(project, "check-ignore", "-q", probe).returncode == 0,
            f"{rel} is git-ignored",
            f"{rel} is NOT git-ignored (add it to .gitignore)",
        )
        report.line(
            not _git(project, "log", "--all", "--oneline", "--", rel).stdout.strip(),
            f"{rel} never committed",
            f"{rel} appears in git history",
        )
    # Editor config must stay untracked: a commit made in the container could otherwise add
    # e.g. .vscode/tasks.json, and a later checkout on the host would write it to disk.
    dirs = " ".join(EDITOR_DIRS)
    report.line(
        not _git(project, "ls-files", "--", *EDITOR_DIRS).stdout.strip(),
        f"editor config ({dirs}) is not tracked by git",
        f"editor config is tracked by git: git rm -r --cached {dirs}",
    )
    # A venv outside the hidden paths is writable from the container; code planted in it runs
    # on the host.
    venvs = _unprotected_venvs(project.root, hidden)
    report.line(
        not venvs,
        "no unprotected venv in the repo",
        "unprotected venv in the repo (hide it, or use the hidden .venv/): " + ", ".join(venvs),
        warn=True,
    )
    # Commits made in the container can change tracked read-only files without touching the
    # disk; they land there on pull/checkout/reset/stash. Compare with HEAD.
    watch = [".gitignore"] + [
        r for r in readonly if not r.startswith(".git/") and _git(project, "ls-files", "--", r).stdout.strip()
    ]
    if _git(project, "rev-parse", "-q", "--verify", "HEAD").returncode != 0:
        print("WARN  no commits yet: protected files can't be compared with HEAD")
    else:
        report.line(
            _git(project, "diff", "--quiet", "HEAD", "--", *watch).returncode == 0,
            f"protected files match HEAD ({' '.join(watch)})",
            f"protected files differ from HEAD: git diff HEAD -- {' '.join(watch)}",
            warn=True,
        )
    return report.ok
