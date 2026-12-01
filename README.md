# Claude Code dev container template

A reusable setup for running Claude Code in an isolated dev container. Claude works in your
repo, but it can't see your secrets, use your SSH keys or git credentials, or change anything
your own machine would later run. Claude runs in a tmux session inside the container, so it
keeps working when you close the terminal.

```
host (the machine running Docker)                you, your editor, git push: see everything
  └── dev container                              Claude: sees the repo, minus protected paths;
        └── tmux session "claude"                no credentials, no editor connection
```

- The container is started from the command line with the Dev Containers CLI (`host/up`),
  never by an editor. Editors that connect to a container ("Reopen in Container", "Attach")
  forward your SSH agent, git credentials and display into it, which defeats the isolation.
- You edit, review, run the app and push on the host, in any editor, on the same folder.
  Claude's changes appear there immediately.

## Contents

| Path | Purpose |
|---|---|
| `.devcontainer/devcontainer.json` | Container definition. Per-project settings, including the **protected paths** (`mounts`). |
| `.devcontainer/Dockerfile` | Ubuntu 24.04 image: system update, tmux, Python venv, optional Playwright, sudo removed. |
| `.devcontainer/host/up` | Start or rebuild the container, check isolation, attach to Claude. |
| `.devcontainer/host/spin_up_claude` | Attach to the `claude` tmux session (creates it; doesn't start Claude itself). |
| `.devcontainer/host/check_isolation` | Verifies every guarantee below, including all protected paths. |
| `.devcontainer/host/protected_paths` | Lists the protected paths; creates missing ones before each start. |
| `.devcontainer/host/devlib.py` | Code shared by the scripts above. |
| `.gitignore` | Entries to merge into each project's `.gitignore`. |

The scripts are typed Python 3.10+ with the standard library only, and run **on the host**, never
in the container. `devcontainer-lock.json` is generated in each project on the first build: commit it,
because it pins the feature versions. Don't copy one between projects.

## Adding the setup to a project

1. Copy `.devcontainer/` into the project, and merge `.gitignore` into the project's `.gitignore`.
2. In `devcontainer.json`:
   - `"name"`: the project's name.
   - `APT_PACKAGES` (under `"build"`): system packages the project needs, space-separated.
   - Optionally the container user's name (see "The container user").
   - The PROTECTED PATHS block: add project specific secrets (see "Protected paths").
   - `postCreateCommand`: the project's dependency setup. The default creates a Python venv and
     installs `requirements.txt`. Remove the Playwright entry if Claude doesn't need a browser,
     together with its block in the `Dockerfile`.
3. Do "Setup per clone" and "First start" below.
4. Commit `.devcontainer/` (including `devcontainer-lock.json`) and `.gitignore`.

Each project gets its own container, volumes and Claude login.

## Protected paths

The repo is mounted at `/workspace`. Every entry in `mounts` with a target inside `/workspace`
replaces that part of it. There are three patterns; only the path changes:

| Pattern | Mount line in `devcontainer.json` | In the container |
|---|---|---|
| Hide a folder | `"source=empty-${devcontainerId},target=/workspace/PATH,type=volume,readonly"` | empty, read-only |
| Hide a file | `"source=/dev/null,target=/workspace/PATH,type=bind,readonly"` | empty, read-only |
| Read-only | `"source=${localWorkspaceFolder}/PATH,target=/workspace/PATH,type=bind,readonly"` | visible, not writable |

**To add one:**
1. Add a line to the PROTECTED PATHS block in `mounts`.
2. If it's hidden, add it to `.gitignore`. The check fails otherwise.
3. Run `.devcontainer/host/up --rebuild`. The check lists the new path, and it must PASS.

**Rules:**
- Hidden folders and files are created on the host if they're missing; otherwise Docker would
  create them, owned by root. Read-only paths must already exist, except `.vscode/` and `.idea/`.
  If one is missing, the build stops with a message.
- Hide a folder with the volume pattern and a file with `/dev/null`, not the other way round.
- A line without `readonly` makes the check fail, because the path would be writable from the container.

**Protected by default:**

| Path | Mode | Why |
|---|---|---|
| `.venv/` | hidden | the host's venv: code planted there would run on the host |
| `.devcontainer/` | read-only | Claude can read its own config, but not loosen its sandbox or change the host scripts |
| `.vscode/`, `.idea/` | read-only | your editor runs tasks, run configurations and settings from these |
| `.git/hooks/` | hidden | git on the host would run them |
| `.git/config` | read-only | git on the host runs commands configured here (`core.fsmonitor`, filters, `core.hooksPath`) |

**What else is worth protecting:**
- **Hide** secrets of any kind: `.env*` files, keys and certificates, cloud credential files,
  local config with tokens, database dumps with real data. Also hide any other venv the host uses.
- **Make read-only** anything that **runs automatically on the host**: `.envrc` (direnv runs it when
  you `cd` into the folder), `.pre-commit-config.yaml` if pre-commit hooks are installed on the
  host, `requirements-private.txt` (see "Private dependencies"), and config files that host-side
  tools pick up on their own.

## What the container can and can't do

Besides the protected paths:
- It runs as a non-root user (with your user ID), with **no sudo** and no extra
  capabilities, so nothing inside can undo the protected paths.
- **No SSH agent, no git credentials, no display, no editor connection.** Claude can commit,
  but not push. git and ssh never wait for a password prompt: anything that needs credentials
  fails right away.
- Claude Code is installed at build time, owned by root: nothing in the container can modify it,
  and it doesn't update itself. `up --fresh` updates it.
- Claude's login, settings and conversations are kept in a Docker volume across rebuilds.

`check_isolation` verifies all of this. `up` runs it on every start and won't attach if anything fails.

### The container user

The default name is `dev`. To change it, set the same name in **both** `"remoteUser"` and `"build"` → `"args"` → `"USERNAME"`
in `devcontainer.json`;
the scripts refuse to run if the two differ. Then run `up --rebuild`. The Dockerfile renames the base
image's user, which keeps its user ID, so file ownership still matches your host user.

Nothing else depends on the name. The container's paths are fixed:

| Path in the container | What |
|---|---|
| `/workspace` | the repo |
| `/opt/venv` | the container's Python venv (`$VIRTUAL_ENV`, on PATH everywhere) |
| `/claude-config` | Claude's login, settings and conversations (a Docker volume, kept across rebuilds) |

Changing the name doesn't affect security or behaviour. It only shows up in the prompt.

## Setup on the host (once)

```bash
# Docker Engine (Ubuntu/Debian). Don't use `snap install docker`: it breaks dev containers.
curl -fsSL https://get.docker.com -o get-docker.sh && sudo sh get-docker.sh
sudo usermod -aG docker $USER
sudo apt install -y git python3 python3-venv

# Node 18+ (Ubuntu's own nodejs is too old) and the Dev Containers CLI
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/master/install.sh | bash
source ~/.bashrc && nvm install --lts
npm install -g @devcontainers/cli
```

Log out and back in (or reboot) so the `docker` group applies. Check: `id -nG` lists `docker`,
and `docker run --rm hello-world` works without sudo.

Optional, in `~/.bashrc`: one command for every project, from any folder inside it:

```bash
claude-up() {
  local root
  root="$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "Not inside a git repo." >&2; return 1; }
  [ -x "$root/.devcontainer/host/up" ] || { echo "No dev container setup in $root." >&2; return 1; }
  "$root/.devcontainer/host/up" "$@"
}
```

## Setup per clone

```bash
git clone <repo-url> && cd <repo>
chmod +x .devcontainer/host/*                    # if the executable bit got lost
python3 -m venv .venv                            # host venv, if the project uses Python
.venv/bin/pip install -r requirements.txt        # (+ -r requirements-private.txt, if any)
git config --local user.name "..."               # commit identity; the container reads it
git config --local user.email "..."              # from the repo's (read-only) .git/config
```

Put the secrets into the hidden paths. Missing ones are created empty on the first start.

## First start

From the repo root:

```bash
.devcontainer/host/up
```

The first build takes a couple of minutes. Then the isolation check runs (every line must be PASS;
WARNs explain themselves) and you land in the Claude tmux session. Run `claude` and sign in:

1. Open the link it shows in your browser and approve.
2. The browser then fails to load `http://localhost:<port>/callback?...`, because Claude is
   listening inside the container. Copy that whole URL from the address bar.
3. Open a second tmux window (`Ctrl-b c`), run `curl "<the URL>"`, and switch back (`Ctrl-b n`).
   The URL holds a one-time sign-in code: don't share it.

You only sign in once per project. The login survives rebuilds.

## Daily use

```bash
.devcontainer/host/up                   # start if needed, check isolation, attach to Claude
.devcontainer/host/up --no-attach       # start and check only
.devcontainer/host/up --rebuild         # recreate the container after changing .devcontainer/
.devcontainer/host/up --fresh           # rebuild without cache: latest Claude Code, system updates, base image
.devcontainer/host/up --update-private  # private deps changed: rebuild the wheels, install them
.devcontainer/host/spin_up_claude       # just attach
.devcontainer/host/check_isolation      # just check
```

- Run `up --fresh` now and then (e.g. weekly). That's how Claude Code and the system packages get updated.
- Commit wherever you like, but **push from the host**.
- Run `check_isolation` before `git pull`, `reset`, `checkout` or `stash` on the host.
- To stop the container: `docker stop $(docker ps -q --filter label=devcontainer.local_folder=$PWD)`.

**Your editor:** open the repo folder normally, on the host, and keep a terminal running `up` next to
your code (VS Code: **Terminal: Create New Terminal in Editor Area**). Review Claude's changes in
the editor's git view. Don't install or run Claude on the host. For Shift+Enter / Ctrl+Enter to
insert a new line in Claude in VS Code's terminal, add this to *Preferences: Open Keyboard
Shortcuts (JSON)*:

```json
{ "key": "shift+enter", "command": "workbench.action.terminal.sendSequence",
  "args": { "text": "\u001b\r" }, "when": "terminalFocus" },
{ "key": "ctrl+enter", "command": "workbench.action.terminal.sendSequence",
  "args": { "text": "\u001b\r" }, "when": "terminalFocus" }
```

## Working with Claude in the terminal

**tmux** (the session `claude`, inside the container):
- `Ctrl-b d` detaches; Claude keeps working. `up` or `spin_up_claude` reattaches. Closing the
  terminal does the same as detaching. A rebuild ends the session, but the conversations are
  kept (`claude -c` continues the last one).
- `Ctrl-b c` opens a new window, `Ctrl-b n` / `Ctrl-b p` switch, `Ctrl-b w` lists them. The mouse
  wheel scrolls (`q` leaves scroll mode). Hold **Shift** while selecting text to copy it.
- `Ctrl-b` is tmux's prefix key, so Claude's own `Ctrl+B` (move a command to the background)
  becomes `Ctrl-b Ctrl-b`.

**Claude** (press `?` on an empty prompt for all shortcuts):

| Key / command | What it does |
|---|---|
| `\` then Enter (or Shift+Enter, see above) | New line |
| `@path` | Attach a file, folder or image, e.g. `@screenshots/bug.png` |
| `!command` | Run a shell command; Claude sees the output |
| `Esc` / `Esc Esc` | Interrupt / rewind the conversation and Claude's file changes |
| `Shift+Tab` | Permission mode: default → accept edits → plan |
| `Ctrl+G` | Write the prompt in a text editor (`$EDITOR`) |
| `Ctrl+O` | Show the full detail of what Claude ran |
| `/init`, `/memory` | Create / edit `CLAUDE.md`, the project instructions Claude reads every time |
| `/clear`, `/resume`, `claude -c` | New conversation / pick an earlier one / continue the last one |
| `/rc` | Remote Control: continue this session from claude.ai/code or the phone app |

**Screenshots:** you can't paste images into the terminal. Save them into `screenshots/` (it's
git-ignored), then reference them with `@screenshots/x.png`.

**Conversations** are stored in the container's `/claude-config/projects/-workspace/`, one
`.jsonl` file each, and are deleted after 30 days without use (change this with
`cleanupPeriodDays` in `/claude-config/settings.json`). Several Claudes can run at once, one per tmux window, but they share
the working tree; for parallel tasks, use separate `git worktree`s.

## Private dependencies (optional, Python)

The container has no credentials, so it can't install `git+ssh://` requirements. Keep those in
`requirements-private.txt`, not in `requirements.txt`, and **uncomment its read-only mount** in
`devcontainer.json`. `up` refuses to build them otherwise, because building a package runs its
code on the host.

`up` builds them as wheels on the host into `.wheels/`, using your git access. It does that on
the first start, on `--rebuild` and `--fresh`, and on `--update-private`. The container installs
`requirements.txt` and the wheels in one pip call, so their version pins are resolved together.

- A failed build keeps the existing wheels. `--rebuild` then continues with them and prints a
  warning; `--update-private` stops.
- `.wheels/` is writable from the container. That's fine only because the host never installs from
  it. Never `pip install .wheels/...` on the host.
- A library with compiled code is built for the host's Python version (e.g. `cp312`) and C library
  (tag `linux_x86_64`). The container needs the same Python minor version, and a glibc at least as
  new as the host's (2.39 in Ubuntu 24.04).

## Changing the setup

1. Edit `.devcontainer/` on the host. It's read-only in the container. In `devcontainer.json`,
   comments must be whole lines starting with `//`, because the scripts read this file too.
2. Run `.devcontainer/host/up --rebuild`.
3. Review the diff before committing.

Never add `--privileged` or `--cap-add=SYS_ADMIN`, never put sudo back, and never mount host
secrets (`~/.ssh`, cloud credentials, the Docker socket) into the container.

## What is NOT covered

- **Network access is unrestricted.** Claude can send anything it can read (the repo, its own
  Claude login) anywhere. To limit this, add an egress firewall, such as Anthropic's reference
  `init-firewall.sh` (in the `anthropics/claude-code` repo, `.devcontainer/`). It needs
  `NET_ADMIN`/`NET_RAW`.
- **Everything not protected is writable.** Keep secrets out of logs, caches and other files.
- **Code you run on the host is code Claude can edit.** That includes the app itself,
  `requirements.txt` (installing a package runs its code), `make`, `npm run`, and editor features
  that run project code automatically (e.g. VS Code's Python test discovery imports
  `conftest.py`). Review the diff before running it with real secrets.
- **Commits from the container can change any tracked file**, including protected ones, without
  touching the files on disk. Those changes reach your disk when you `pull`, `checkout`, `reset` or
  `stash` on the host. `check_isolation` warns when tracked read-only files differ from HEAD.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Can't reach Docker` / `permission denied ... docker.sock` | `getent group docker` must list you. If it does, an old session still has the old groups: reboot, or close what survives a new login (`tmux kill-server` for a tmux server started earlier; with VS Code Remote-SSH: **Kill VS Code Server on Host**). |
| `devcontainer: command not found` | Install Node and the CLI. With nvm, open a new shell first. |
| `Permission denied` running a script | `chmod +x .devcontainer/host/*`, and commit the mode. Never use sudo for these scripts. |
| Build stops: `protected_paths: X doesn't exist` | A read-only path is missing. Create it (`mkdir` or `touch`), or remove its mount. |
| Check fails "X is hidden" / "X is read-only" | The mount isn't applied: `up --rebuild`. |
| Check fails "mounted WITHOUT readonly" | Add `,readonly` to that mount line. |
| Check fails "X is NOT git-ignored" | Add the hidden path to `.gitignore` before any `git add`. |
| Check fails "no editor attached", "SSH agent socket" or "credential helper" | An editor connected to the container. Run `up --rebuild`, and don't attach editors. |
| `"remoteUser" (…) and "USERNAME" (…) must be the same` | Set the same container user name in both places in `devcontainer.json`. |
| `Can't read .../devcontainer.json` | A JSON error, or a `//` comment after code on the same line. Put comments on their own line. |
| Check fails "editor config is tracked by git" | `git rm -r --cached .vscode .idea`, then commit. |
| Setup hangs or fails cloning a `git+ssh` dependency | It belongs in `requirements-private.txt`. |
| Building private wheels fails | The host terminal needs access to the private repos: `ssh -T git@github.com` must greet you. |
| A `postCreateCommand` step fails | The real error is above the stack trace in the log `up` prints. Entries run in parallel: chain dependent steps with `&&` in a single entry. |
| Build fails at `rm -f /etc/sudoers.d/vscode` | The file name differs in the base image: check `ls /etc/sudoers.d` and update the Dockerfile. |
| The browser can't connect after you approve the sign-in | Expected: finish with `curl "<callback URL>"` inside the container (see "First start"). |
