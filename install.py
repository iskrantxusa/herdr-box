#!/usr/bin/python3 -I
"""Install herdr-box and its sing-box gateway for the current Linux user."""
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import select
import shutil
import subprocess
import sys
import tarfile
import tempfile
import termios

ROOT = Path(__file__).resolve().parent
VERSION = "1.14.8"
RELEASES = {
    "x86_64": ("amd64", "6e8f1df4be5a483351e55a2e6ab24e21b7a2c804d2d787a7899c7a969ee9f9b7"),
    "aarch64": ("arm64", "26f6c5b2d0b5aa6d7397e55dfe594bdcd4cdb2a40e196bbe01c2acacd111fd70"),
}


def compatible(binary):
    result = subprocess.run([binary, "version"], capture_output=True, text=True)
    return (result.returncode == 0
            and re.search(r"^sing-box version 1\.14\.\d+$", result.stdout, re.M)
            and re.search(r"^Tags: .*\bwith_gvisor\b", result.stdout, re.M))


def download_gateway(stage):
    arch = platform.machine()
    if arch not in RELEASES:
        raise ValueError(f"For {arch}, install sing-box 1.14.x with gVisor on PATH")
    asset, checksum = RELEASES[arch]
    package = f"sing-box-{VERSION}-linux-{asset}"
    archive = stage / "release.tar.gz"
    url = f"https://github.com/SagerNet/sing-box/releases/download/v{VERSION}/{package}.tar.gz"
    subprocess.run(["curl", "-fLsS", "--retry", "3", "-o", archive, url], check=True)
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != checksum:
            raise ValueError("The sing-box archive failed SHA-256 verification")
    binary = stage / "sing-box"
    with tarfile.open(archive, "r:gz") as tar:
        member = tar.getmember(f"{package}/sing-box")
        if not member.isfile():
            raise ValueError("Missing sing-box executable in archive")
        with tar.extractfile(member) as src, binary.open("wb") as dst:
            shutil.copyfileobj(src, dst)
    binary.chmod(0o755)
    if not compatible(binary):
        raise ValueError("Downloaded sing-box does not support the required configuration")
    return binary


def choose_plugins():
    selected = []
    if not sys.stderr.isatty():
        return selected
    try:
        # With curl | sh, stdin carries the bootstrap script.
        with open("/dev/tty", "rb", buffering=0) as tty:
            if os.tcgetpgrp(tty.fileno()) != os.getpgrp():
                return selected
            for name in ("Ponytail", "OpenSpec"):
                print(f"Enable {name} for all four agents on first launch? [y/N] (60s) ",
                      end="", file=sys.stderr, flush=True)
                if not select.select([tty], [], [], 60)[0]:
                    termios.tcflush(tty, termios.TCIFLUSH)
                    print("\nTimed out, skipping " + name, file=sys.stderr)
                    continue
                answer = tty.read(4096).decode(errors="replace").strip().lower()
                if answer in ("y", "yes", "д", "да"):
                    selected.append(name.lower())
    except (OSError, termios.error):
        # The controlling terminal may be absent or disconnected.
        pass
    return selected


def initial_config(selected):
    template = (ROOT / "config.example.toml").read_text()
    if not selected:
        return template
    sources = {f"# [plugins.{name}]" for name in selected}
    blocks = template.split("\n\n")
    for i, block in enumerate(blocks):
        if block.startswith("# [agents."):
            block = re.sub(r"^# plugins = .*$", "# plugins = " + json.dumps(selected), block, flags=re.M)
        elif block.partition("\n")[0] not in sources:
            continue
        blocks[i] = re.sub(r"^# ", "", block, flags=re.M)
    return "\n\n".join(blocks)


def install(bindir, config):
    bindir.mkdir(parents=True, exist_ok=True)
    local = bindir / "sing-box"
    # Check the binary that will be found with the documented PATH ordering.
    gateway = local if local.is_file() else shutil.which("sing-box")
    with tempfile.TemporaryDirectory(dir=bindir) as tmp:
        stage = Path(tmp)
        if not gateway or not compatible(gateway):
            if os.path.lexists(local):
                raise ValueError(f"Check {local}. Expected sing-box 1.14.x with gVisor")
            download_gateway(stage).replace(local)
            gateway = local
        for name in ("herdr-clipboard", "herdr-extensions", "herdr-box"):
            binary = stage / name
            shutil.copyfile(ROOT / name, binary)
            binary.chmod(0o755)
            binary.replace(bindir / name)
    config.parent.mkdir(parents=True, exist_ok=True)
    if not config.is_file():
        contents = initial_config(choose_plugins())
        # Publish a complete, private config without overwriting a concurrent install.
        with tempfile.NamedTemporaryFile(dir=config.parent) as tmp:
            tmp.write(contents.encode())
            tmp.flush()
            try:
                os.link(tmp.name, config)
            except FileExistsError:
                if not config.is_file():
                    raise ValueError(f"Expected a config file at {config}") from None
    print(f"Launcher: {bindir / 'herdr-box'}\nGateway: {gateway}\nConfig: {config}")


if __name__ == "__main__":
    if sys.platform != "linux" or os.getuid() == 0:
        sys.exit("Run as a regular Linux user, without sudo")
    try:
        config_home = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
        install(Path.home() / ".local/bin", Path(config_home) / "herdr-box/config.toml")
        print("Start your proxy or tunnel, then run ~/.local/bin/herdr-box from a project directory.")
    except (OSError, ValueError, tarfile.TarError, KeyError, subprocess.CalledProcessError) as error:
        sys.exit(f"herdr-box: {error}")
