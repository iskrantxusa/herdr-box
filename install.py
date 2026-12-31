#!/usr/bin/python3 -I
"""Install herdr-box and its sing-box gateway for the current Linux user."""
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile

if sys.version_info < (3, 11):
    sys.exit("Python 3.11+ is required at /usr/bin/python3")

import tomllib

ROOT = Path(__file__).resolve().parent
host = runpy.run_path(str(ROOT / "herdr-host"))
status = host["status"]
prompt = host["prompt"]
confirm = host["confirm"]


def choose_plugins():
    return [name.lower() for name in ("Ponytail", "OpenSpec")
            if confirm(f"Enable {name} for all four agents on first launch?")]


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
    # Edit top-level strings and the package list. Verify the whole parsed config below.
    before = tomllib.loads(original)
    text = original
    for key, value in changes.items():
        quoted = json.dumps(value, ensure_ascii=False)
        if key not in before:
            text = f"{key} = {quoted}\n" + text
            continue
        pattern = rf'''^([ \t]*{key}[ \t]*=[ \t]*)(?:"(?:\\.|[^"\\\n])*"|'[^'\n]*')'''
        if key == "packages":
            pattern = r"^([ \t]*packages[ \t]*=[ \t]*)\[[^\]]*\]"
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
    if host["is_wsl"]():
        print("  WSL proxy: socks5://127.0.0.1:3128   Windows proxy: socks5://windows.wsl.invalid:3128\n"
              "  Tunnel needs a VPN address visible in 'ip -4 addr'. For a Windows-only VPN,\n"
              "  use a Windows proxy restricted to that VPN.", file=sys.stderr)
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
    elif current["clipboard"] != "off" and confirm("Clipboard tools missing. Disable clipboard integration?"):
        updates["clipboard"] = "off"
    else:
        print("  Skipping clipboard setup. Clipboard tools are missing.", file=sys.stderr)
    updates["shell"] = choice("Pane shell", ("bash", "zsh"), current["shell"])
    standard = tomllib.loads(initial_config([]))["packages"]
    packages = current.get("packages", [])
    if not isinstance(packages, list) or not all(isinstance(p, str) for p in packages):
        raise ValueError("Fix packages in the editor. Expected a list of package names.")
    print("  Full adds these container packages. Minimal removes only these names.\n  "
          + ", ".join(standard), file=sys.stderr)
    preset = choice("Extra packages", ("keep", "full", "minimal"), "keep")
    if preset == "full":
        updates["packages"] = packages + [p for p in standard if p not in packages]
    elif preset == "minimal" and packages:
        updates["packages"] = [p for p in packages if p not in standard]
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
    host["check_platform"]()
    host["wsl_hints"]()
    clipboard = host["check_packages"](fix=True)
    print("  Required commands are available.", file=sys.stderr)
    status("[2/5] Checking rootless Podman")
    host["check_runtime"]()
    status("[3/5] Preparing the sing-box gateway")
    bindir.mkdir(parents=True, exist_ok=True)
    gateway = host["ensure_gateway"](bindir, install=True)
    print(f"  Ready: {gateway}", file=sys.stderr)
    status("[4/5] Installing launcher and helpers")
    with tempfile.TemporaryDirectory(dir=bindir) as tmp:
        stage = Path(tmp)
        for name in ("herdr-host", "herdr-opencode", "herdr-clipboard", "herdr-extensions", "herdr-box"):
            binary = stage / name
            shutil.copyfile(ROOT / name, binary)
            binary.chmod(0o644 if name in ("herdr-host", "herdr-opencode") else 0o755)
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
    print(f"Start your proxy or tunnel. Check it with {bindir / 'herdr-box'} doctor.\n"
          f"Run {bindir / 'herdr-box'} from your project directory.")


if __name__ == "__main__":
    if sys.platform != "linux" or os.getuid() == 0:
        sys.exit("Run as a regular Linux user, without sudo")
    try:
        config_home = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
        install(Path.home() / ".local/bin", Path(config_home) / "herdr-box/config.toml")
    except (OSError, ValueError, tarfile.TarError, KeyError, subprocess.CalledProcessError) as error:
        status(f"herdr-box: {error}", "31")
        sys.exit(1)
