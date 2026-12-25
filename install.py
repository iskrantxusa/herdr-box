#!/usr/bin/python3 -I
"""Install herdr-box and its sing-box gateway for the current Linux user."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import runpy
import select
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import termios

if sys.version_info < (3, 11):
    sys.exit("Python 3.11+ is required at /usr/bin/python3")

import tomllib

ROOT = Path(__file__).resolve().parent
VERSION = "1.14.8"
RELEASES = {
    "x86_64": ("amd64", "6e8f1df4be5a483351e55a2e6ab24e21b7a2c804d2d787a7899c7a969ee9f9b7"),
    "aarch64": ("arm64", "26f6c5b2d0b5aa6d7397e55dfe594bdcd4cdb2a40e196bbe01c2acacd111fd70"),
}


def status(message, color="36"):
    if sys.stderr.isatty() and "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb":
        message = f"\033[1;{color}m{message}\033[0m"
    print(message, file=sys.stderr, flush=True)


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
    print(f"  Downloading {package}", file=sys.stderr)
    progress = "--progress-bar" if sys.stderr.isatty() else "--silent"
    subprocess.run(["curl", "-fLS", progress, "--retry", "3", "-o", archive, url], check=True)
    print("  Verifying SHA-256 and gVisor support", file=sys.stderr)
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


def prompt(question, timeout=60):
    if not sys.stderr.isatty():
        return None
    try:
        # With curl | sh, stdin carries the bootstrap script.
        with open("/dev/tty", "rb", buffering=0) as tty:
            if os.tcgetpgrp(tty.fileno()) != os.getpgrp():
                return None
            suffix = f" ({timeout}s)" if timeout else ""
            print(f"{question}{suffix} ", end="", file=sys.stderr, flush=True)
            if not select.select([tty], [], [], timeout)[0]:
                termios.tcflush(tty, termios.TCIFLUSH)
                print("\nTimed out, skipping.", file=sys.stderr)
                return None
            line = tty.read(4096)
            return line.decode(errors="replace").strip() if line else None
    except (OSError, termios.error):
        # The controlling terminal may be absent or disconnected.
        return None


def confirm(question):
    return (prompt(question + " [y/N]") or "").lower() in ("y", "yes", "д", "да")


def choose_plugins():
    return [name.lower() for name in ("Ponytail", "OpenSpec")
            if confirm(f"Enable {name} for all four agents on first launch?")]


def package_command(distro, missing):
    if distro in ("debian", "ubuntu", "linuxmint"):
        command = ["sudo", "apt", "install"]
        uidmap, ip, nsenter, xlib = "uidmap", "iproute2", "util-linux", "python3-xlib"
    elif distro == "fedora":
        command = ["sudo", "dnf", "install"]
        uidmap, ip, nsenter, xlib = "shadow-utils", "iproute", "util-linux-core", "python3-xlib"
    elif distro == "arch":
        command = ["sudo", "pacman", "-S", "--needed"]
        uidmap, ip, nsenter, xlib = "shadow", "iproute2", "util-linux", "python-xlib"
    else:
        return []
    packages = {"newuidmap": uidmap, "newgidmap": uidmap, "ip": ip, "nsenter": nsenter, "Xlib": xlib}
    return [*command, *dict.fromkeys(packages.get(name, name) for name in missing)]


def missing_tools():
    required = [name for name in ("podman", "newuidmap", "newgidmap", "ip", "nsenter", "curl", "tar")
                if not shutil.which(name)]
    optional = [name for name in ("tmux", "xclip") if not shutil.which(name)]
    if importlib.util.find_spec("Xlib") is None:
        optional.append("Xlib")
    return required, optional


def check_packages():
    required, optional = missing_tools()
    if not required and not optional:
        return True
    if required:
        print("Missing required commands:", ", ".join(required), file=sys.stderr)
    if optional:
        print("Missing optional X11 clipboard tools:", ", ".join(optional), file=sys.stderr)
    try:
        distro = platform.freedesktop_os_release().get("ID")
    except OSError:
        distro = None
    command = package_command(distro, required + optional)
    if command:
        print("Suggested command:", *command, file=sys.stderr)
        if shutil.which("sudo") and shutil.which(command[1]) and confirm("Run this command now?"):
            # Keep the package manager's own prompts off the bootstrap pipe.
            with open("/dev/tty", "rb") as tty:
                result = subprocess.run(command, stdin=tty)
            if result.returncode:
                print("Package installation did not complete.", file=sys.stderr)
            required, optional = missing_tools()
    if required:
        raise ValueError("Install the missing commands and rerun the installer: " + ", ".join(required))
    if optional:
        print('X11 clipboard unavailable. Use clipboard = "off" until the tools are installed.', file=sys.stderr)
    return not optional


def check_runtime():
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    if not (os.path.isabs(runtime) and os.path.isdir(runtime) and os.access(runtime, os.W_OK | os.X_OK)
            and os.stat(runtime).st_uid == os.getuid()):
        raise ValueError("XDG_RUNTIME_DIR must be a writable directory owned by you. Log in as a regular user.")
    if not os.access("/dev/net/tun", os.R_OK | os.W_OK):
        raise ValueError("Ask your administrator to enable /dev/net/tun with read and write access for your user.")
    # Check the effective mappings, including ranges provided by NSS.
    result = subprocess.run(["podman", "--remote=false", "unshare", "sh", "-ec",
                             'test "$(id -u)" = 0; cat /proc/self/uid_map; echo gid; cat /proc/self/gid_map'],
                            capture_output=True, text=True)
    if result.returncode:
        raise ValueError("Rootless Podman failed. Check 'podman unshare id' and subuid/subgid ranges.\n"
                         + result.stderr.strip())
    uid_map, _, gid_map = result.stdout.partition("gid")
    for kind, mapping in (("subuid", uid_map), ("subgid", gid_map)):
        if not any(int(start) <= 1000 < int(start) + int(count)
                   for start, _, count in (line.split() for line in mapping.splitlines() if line.strip())):
            raise ValueError(f"Rootless Podman cannot map ID 1000. Ask your administrator to check {kind} ranges.")
    print("  UID/GID mappings, runtime directory and TUN are ready.", file=sys.stderr)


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


def save_settings(path, original, changes):
    # Only edit simple top-level strings. Preserve comments and multiline recipes.
    before = tomllib.loads(original)
    text = original
    for key, value in changes.items():
        quoted = json.dumps(value, ensure_ascii=False)
        if key not in before:
            text = f"{key} = {quoted}\n" + text
            continue
        pattern = rf'''^([ \t]*{key}[ \t]*=[ \t]*)(?:"(?:\\.|[^"\\\n])*"|'[^'\n]*')'''
        text = re.sub(pattern, lambda m: m[1] + quoted, text, count=1, flags=re.M)
    if tomllib.loads(text) != before | changes:
        raise ValueError("Custom TOML layout. Use the editor to change these settings.")
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / "config.toml"
        staged.write_text(text)
        staged.chmod(0o600)
        if path.read_text() != original:
            raise ValueError("The config changed during setup. Your edits were preserved.")
        staged.replace(path)


def choice(label, options, current):
    while True:
        answer = prompt(f"{label} ({' / '.join(options)}) [{current}]", timeout=None)
        if answer is None:
            raise EOFError
        value = answer.lower() or current
        if value in options:
            return value


def wizard(path, clipboard):
    path = path.resolve(strict=True)
    original = path.read_text()
    current = {"network": "proxy", "clipboard": "manual", "shell": "bash", **tomllib.loads(original)}
    status("Setup wizard  |  Enter keeps the current value. Ctrl+C cancels.")
    mode = choice("Network", ("proxy", "tunnel"), current["network"])
    key = "proxy" if mode == "proxy" else "tunnel_ip"
    label = "Proxy URL (socks5/http/https, no credentials)" if mode == "proxy" else "Local tunnel IPv4"
    default = current.get(key, "")
    if not isinstance(default, str):
        raise ValueError(f"Fix {key} in the editor. Expected a string.")
    display = "hidden" if re.search(r"[@?#\x00-\x1f]", default) else default
    validate = runpy.run_path(str(ROOT / "herdr-box"))["upstream_for"]
    while True:
        answer = prompt(f"{label} [{display or 'required'}]", timeout=None)
        if answer is None:
            raise EOFError
        if "@" in answer:
            print("  Use the editor to set proxy credentials.", file=sys.stderr)
            continue
        updates = {"network": mode, key: answer or default}
        try:
            validate(updates, None)
            break
        except ValueError:
            hint = "Use a URL such as socks5://127.0.0.1:3128." if mode == "proxy" else "Use the VPN's local IPv4."
            print("  " + hint, file=sys.stderr)
    if clipboard:
        print("  Shared clipboard lets every agent read and replace host clipboard contents.", file=sys.stderr)
        updates["clipboard"] = choice("Clipboard", ("off", "manual", "shared"), current["clipboard"])
    elif current["clipboard"] != "off" and confirm("X11 tools missing. Disable clipboard integration?"):
        updates["clipboard"] = "off"
    else:
        print("  Skipping clipboard setup. X11 tools are missing.", file=sys.stderr)
    updates["shell"] = choice("Pane shell", ("bash", "zsh"), current["shell"])
    changes = {key: value for key, value in updates.items() if value != current.get(key)}
    if changes and confirm("Save changes to " + ", ".join(changes) + "?"):
        save_settings(path, original, changes)
        status("Configuration saved.", "32")
    else:
        print("Configuration unchanged.", file=sys.stderr)


def configure(path, clipboard):
    action = prompt("\n  1  Setup wizard\n  2  Open editor\n  Enter  Finish without changes\nChoose [1/2/Enter]")
    if action == "1":
        wizard(path, clipboard)
    elif action == "2":
        editor = os.environ.get("VISUAL") or os.environ.get("EDITOR") or next(
            (cmd for cmd in ("editor", "nano", "vim", "vi") if shutil.which(cmd)), None)
        command = shlex.split(editor) if editor else []
        if not command:
            raise ValueError(f"No editor found. Set VISUAL or EDITOR, or edit {path} manually.")
        with open("/dev/tty", "r+b", buffering=0) as tty:
            subprocess.run([*command, str(path)], stdin=tty, stdout=tty, stderr=tty, check=True)
        tomllib.loads(path.read_text())
        status("Editor closed. TOML syntax is valid.", "32")


def install(bindir, config):
    status("herdr-box  |  Linux installer")
    status("[1/5] Checking host dependencies")
    clipboard = check_packages()
    print("  Required commands are available.", file=sys.stderr)
    status("[2/5] Checking rootless Podman")
    check_runtime()
    status("[3/5] Preparing the sing-box gateway")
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
        print(f"  Ready: {gateway}", file=sys.stderr)
        status("[4/5] Installing launcher and helpers")
        for name in ("herdr-clipboard", "herdr-extensions", "herdr-box"):
            binary = stage / name
            shutil.copyfile(ROOT / name, binary)
            binary.chmod(0o755)
            binary.replace(bindir / name)
        print(f"  Installed {bindir / 'herdr-box'}", file=sys.stderr)
    status("[5/5] Preparing configuration")
    config.parent.mkdir(parents=True, exist_ok=True)
    created = False
    if not config.is_file():
        contents = initial_config(choose_plugins())
        if not clipboard:
            contents = contents.replace('clipboard = "manual"', 'clipboard = "off"')
        # Publish a complete, private config without overwriting a concurrent install.
        with tempfile.NamedTemporaryFile(dir=config.parent) as tmp:
            tmp.write(contents.encode())
            tmp.flush()
            try:
                os.link(tmp.name, config)
                created = True
            except FileExistsError:
                if not config.is_file():
                    raise ValueError(f"Expected a config file at {config}") from None
    print(f"  {'Created' if created else 'Preserved'} {config}", file=sys.stderr)
    status("\nInstallation complete.", "32")
    try:
        configure(config, clipboard)
    except (KeyboardInterrupt, EOFError):
        print("\nSetup cancelled.", file=sys.stderr)
    print(f"Start your proxy or tunnel, then run {bindir / 'herdr-box'} from your project directory.")


if __name__ == "__main__":
    if sys.platform != "linux" or os.getuid() == 0:
        sys.exit("Run as a regular Linux user, without sudo")
    try:
        config_home = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
        install(Path.home() / ".local/bin", Path(config_home) / "herdr-box/config.toml")
    except (OSError, ValueError, tarfile.TarError, KeyError, subprocess.CalledProcessError) as error:
        status(f"herdr-box: {error}", "31")
        sys.exit(1)
