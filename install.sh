#!/bin/sh
# Download only the files needed by the per-user installer.
set -eu

stop_progress() {
    if [ -n "${spinner:-}" ]; then
        kill "$spinner" 2>/dev/null || :
        wait "$spinner" 2>/dev/null || :
        spinner=
        printf '\r\033[K' >&2
    fi
}

install_herdr_box() {
    if [ "$(id -u)" = 0 ] || [ "$(uname -s)" != Linux ]; then
        echo 'Run as a regular Linux user, without sudo.' >&2
        exit 1
    fi
    for cmd in curl tar /usr/bin/python3; do
        if ! command -v "$cmd" >/dev/null; then
            echo "Missing $cmd. The bootstrap needs curl, tar and Python 3.11+ at /usr/bin/python3." >&2
            if command -v apt >/dev/null; then
                echo "Suggested command: sudo apt install curl tar python3" >&2
            elif command -v dnf >/dev/null; then
                echo "Suggested command: sudo dnf install curl tar python3" >&2
            elif command -v pacman >/dev/null; then
                echo "Suggested command: sudo pacman -S --needed curl tar python" >&2
            fi
            if [ "$cmd" != /usr/bin/python3 ]; then
                echo "Alternatively, use Git and Python 3.11+:" >&2
                echo "git clone https://github.com/iskrantxusa/herdr-box.git && cd herdr-box && ./install.py" >&2
            fi
            exit 1
        fi
    done
    /usr/bin/python3 -I -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else "Python 3.11+ required")'
    tmp=$(mktemp -d)
    spinner=
    trap 'stop_progress; rm -rf -- "$tmp"' EXIT
    trap 'exit 1' HUP INT TERM
    if [ -t 2 ] && [ -z "${NO_COLOR+x}" ] && [ "${TERM:-}" != dumb ]; then
        while :; do
            for tip in ⠁ ⠃ ⠇ ⡇ ⡏ ⡟ ⡿ ⣿; do
                printf '\r\033[K\033[38;5;208m%s\033[0m Downloading herdr-box' "$tip" >&2
                sleep 0.09
            done
        done &
        spinner=$!
    else
        echo "Downloading herdr-box from GitHub..." >&2
    fi
    if ! curl -fsSL --retry 3 'https://codeload.github.com/iskrantxusa/herdr-box/tar.gz/refs/heads/main' -o "$tmp/source.tar.gz" 2>"$tmp/curl.log"; then
        stop_progress
        cat "$tmp/curl.log" >&2
        exit 1
    fi
    if [ -n "$spinner" ]; then
        stop_progress
        printf '\033[38;5;208m█\033[0m ' >&2
    fi
    echo "Downloaded herdr-box." >&2
    tar -xzf "$tmp/source.tar.gz" -C "$tmp" --strip-components=1 \
        herdr-box-main/install.py herdr-box-main/herdr-box herdr-box-main/herdr-host herdr-box-main/herdr-opencode \
        herdr-box-main/herdr-clipboard herdr-box-main/herdr-extensions herdr-box-main/config.example.toml
    /usr/bin/python3 -I "$tmp/install.py"
}

install_herdr_box
