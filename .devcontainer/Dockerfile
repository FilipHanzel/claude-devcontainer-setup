FROM mcr.microsoft.com/devcontainers/base:ubuntu-24.04

# Set in devcontainer.json ("build" -> "args").
ARG USERNAME=vscode
ARG APT_PACKAGES=""
ARG DEBIAN_FRONTEND=noninteractive

# System update, base tools and the project's packages, then clean up.
# tmux: keeps Claude running when the terminal closes or the connection drops.
# python3-venv / python-is-python3: the container venv and a real `python` command
# (an alias wouldn't work in Claude's non-interactive shells).
# The result is cached: `up --fresh` rebuilds it with the latest updates.
RUN apt-get update \
 && apt-get upgrade -y \
 && apt-get install -y --no-install-recommends tmux python3-venv python-is-python3 $APT_PACKAGES \
 && apt-get autoremove -y \
 && apt-get clean \
 && rm -rf /var/lib/apt/lists/*

# The container user. The base image has one called "vscode"; it's renamed if USERNAME differs.
# Renaming keeps its user ID, which the Dev Containers CLI matches to your host user.
RUN if [ "$USERNAME" != vscode ]; then \
      usermod -l "$USERNAME" -d "/home/$USERNAME" -m vscode \
      && groupmod -n "$USERNAME" vscode; \
    fi

# Paths that don't depend on the user name:
#   /opt/venv       the container's Python venv (created by postCreateCommand), on PATH everywhere.
#   /claude-config  Claude's login, settings and history (a volume, kept across rebuilds).
ENV VIRTUAL_ENV=/opt/venv
ENV PATH=/opt/venv/bin:$PATH
RUN mkdir -p /opt/venv /claude-config && chown "$USERNAME:$USERNAME" /opt/venv /claude-config

# tmux defaults: mouse scrolling, long scrollback, no delay after Esc (Esc interrupts Claude).
RUN printf 'set -g mouse on\nset -g history-limit 50000\nset -sg escape-time 10\n' > /etc/tmux.conf

# OPTIONAL: browser for Claude (Playwright). Its system libraries need root, so they're installed
# here; the browser itself is downloaded by postCreateCommand. Remove both if not needed.
RUN python3 -m venv /tmp/pw \
 && /tmp/pw/bin/pip install --no-cache-dir playwright \
 && /tmp/pw/bin/playwright install-deps chromium \
 && rm -rf /tmp/pw \
 && apt-get clean \
 && rm -rf /var/lib/apt/lists/*

# PROJECT-SPECIFIC: anything else that needs root goes here (packages: use APT_PACKAGES).

# Keep last: remove passwordless sudo, so nothing in the container can become root.
# The base image grants it in this file, named after its original user (also after renaming).
# (If the build fails here, check `ls /etc/sudoers.d` in the base image for the real name.)
RUN rm -f /etc/sudoers.d/vscode

USER $USERNAME
