#!/bin/sh
# Download only the files needed by the per-user installer.
set -eu

install_herdr_box() {
    if [ "$(id -u)" = 0 ] || [ "$(uname -s)" != Linux ]; then
        echo 'Run as a regular Linux user, without sudo.' >&2
        exit 1
    fi
    for cmd in curl tar /usr/bin/python3 podman ip nsenter; do
        if ! command -v "$cmd" >/dev/null; then
            echo "Missing dependency: $cmd. See the Linux prerequisites in the README." >&2
            exit 1
        fi
    done
    /usr/bin/python3 -I -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else "Python 3.11+ required")'
    tmp=$(mktemp -d)
    trap 'rm -rf -- "$tmp"' EXIT
    trap 'exit 1' HUP INT TERM
    curl -fsSL --retry 3 'https://codeload.github.com/iskrantxusa/herdr-box/tar.gz/refs/heads/main' -o "$tmp/source.tar.gz"
    tar -xzf "$tmp/source.tar.gz" -C "$tmp" --strip-components=1 \
        herdr-box-main/install.py herdr-box-main/herdr-box \
        herdr-box-main/herdr-clipboard herdr-box-main/herdr-extensions herdr-box-main/config.example.toml
    /usr/bin/python3 -I "$tmp/install.py"
}

install_herdr_box
