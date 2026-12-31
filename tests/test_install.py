import io
import os
from pathlib import Path
import runpy
import subprocess
import tarfile
import tempfile
import time
import tomllib
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
installer = runpy.run_path(str(ROOT / "install.py"))
module = installer["install"].__globals__
host = installer["host"]
checks = host["check_packages"].__globals__


class InstallerTest(unittest.TestCase):
    def test_progress_interrupt_and_plain_output(self):
        for env in ({}, {"NO_COLOR": ""}, {"TERM": "dumb"}):
            with (patch.dict(os.environ, env, clear=True), patch("sys.stderr", new_callable=io.StringIO) as err,
                  patch.object(err, "isatty", return_value=True)):
                with self.assertRaises(KeyboardInterrupt):
                    with host["progress"]("Fetching") as show:
                        show("Installing", step=3)
                        if not env:
                            time.sleep(.42)
                        raise KeyboardInterrupt
                output = err.getvalue()
                if env:
                    self.assertEqual(output, "Fetching\nInstalling\n")
                else:
                    self.assertIn("\033[38;5;208m██⠃", output)
                    self.assertIn("\033[38;5;208m██⠇", output)
                    self.assertTrue(output.endswith("\033[KInstalling\n"))
                    with host["progress"]("Fetching") as show:
                        show("Saving", step=2)
                    self.assertTrue(err.getvalue().endswith("\033[38;5;208m██\033[0m Saving\n"))

    def test_package_commands(self):
        names = ["podman", "newuidmap", "newgidmap", "ip", "nsenter", "Xlib"]
        for distro in ("debian", "ubuntu", "linuxmint"):
            self.assertEqual(host["package_command"](distro, names),
                             "sudo apt install podman uidmap iproute2 util-linux python3-xlib".split())
        self.assertEqual(host["package_command"]("fedora", names),
                         "sudo dnf install podman shadow-utils iproute util-linux-core python3-xlib".split())
        self.assertEqual(host["package_command"]("arch", names),
                         "sudo pacman -S --needed podman shadow iproute2 util-linux python-xlib".split())
        self.assertEqual(host["package_command"]("unknown", names), [])

    def test_packages_require_consent_and_recheck(self):
        missing = Mock(return_value=(["podman"], ["tmux"]))
        confirm = Mock(return_value=False)
        with (patch.dict(checks, missing_tools=missing, confirm=confirm),
              patch("platform.freedesktop_os_release", return_value={"ID": "ubuntu"}),
              patch("shutil.which", return_value="/usr/bin/mock"), patch("builtins.open"),
              patch("subprocess.run") as run, patch("sys.stderr")):
            with self.assertRaisesRegex(ValueError, "podman"):
                host["check_packages"]()
            run.assert_not_called()
            confirm.assert_not_called()
            with self.assertRaisesRegex(ValueError, "podman"):
                host["check_packages"](fix=True)
            confirm.assert_called_once()
            run.assert_not_called()
            confirm.return_value = True
            run.return_value.returncode = 0
            missing.side_effect = [(["podman"], ["tmux"]), ([], ["tmux"]), ([], [])]
            self.assertFalse(host["check_packages"](fix=True))
            self.assertEqual(run.call_args.args[0], ["sudo", "apt", "install", "podman", "tmux"])
            self.assertTrue(host["check_packages"]())
            self.assertEqual(run.call_count, 1)

    def test_runtime_checks(self):
        maps = "0 1000 1\n1 100000 65536\n"
        with (tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, XDG_RUNTIME_DIR=tmp),
              patch("os.access", return_value=True) as access, patch("subprocess.run") as run):
            run.return_value.returncode = 0
            run.return_value.stdout = maps + "gid\n" + maps
            host["check_runtime"]()
            for uid, gid, error in [(maps, "0 1000 1", "subgid"), ("0 1000 1", maps, "subuid")]:
                run.return_value.stdout = uid + "\ngid\n" + gid
                with self.assertRaisesRegex(ValueError, error):
                    host["check_runtime"]()
            run.return_value.returncode = 1
            run.return_value.stderr = "unshare failed"
            with self.assertRaisesRegex(ValueError, "unshare failed"):
                host["check_runtime"]()
            access.side_effect = lambda path, mode: path != "/dev/net/tun"
            with self.assertRaisesRegex(ValueError, "/dev/net/tun"):
                host["check_runtime"]()
            os.environ["XDG_RUNTIME_DIR"] = ""
            with self.assertRaisesRegex(ValueError, "XDG_RUNTIME_DIR"):
                host["check_runtime"]()

    def test_wizard(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            text = installer["initial_config"](["openspec"]).replace("127.0.0.1", "user:secret@127.0.0.1")
            path.write_text(text)
            prompt = Mock(side_effect=["1", "", "", "", "", ""])
            with patch.dict(module, prompt=prompt), patch.dict(checks, prompt=prompt), patch("sys.stderr"):
                installer["configure"](path, True)
                self.assertNotIn("secret", str(prompt.call_args_list))
                self.assertEqual(path.read_text(), text)
                prompt.side_effect = ["1", "tunnel", "bad", "10.8.0.2", "off", "zsh", "minimal", "n"]
                installer["configure"](path, True)
                self.assertEqual(path.read_text(), text)
                prompt.side_effect = ["1", "tunnel", "10.8.0.2", "off", "zsh", "", "y"]
                installer["configure"](path, True)
            expected = dict(tomllib.loads(text), network="tunnel", tunnel_ip="10.8.0.2",
                            clipboard="off", shell="zsh")
            self.assertEqual(tomllib.loads(path.read_text()), expected)
            self.assertIn('shell = "zsh" # bash or zsh', path.read_text())
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with self.assertRaisesRegex(ValueError, "changed"):
                installer["save_settings"](path, text, {"shell": "zsh"})

    def test_wizard_package_presets(self):
        with tempfile.TemporaryDirectory() as tmp, patch("sys.stderr"):
            path = Path(tmp) / "config.toml"
            original = installer["initial_config"](["openspec"]).replace('packages = [', 'packages = ["jq",')
            path.write_text(original)
            for preset, expected in [("minimal", ["jq"]), ("full", tomllib.loads(original)["packages"])]:
                answers = Mock(side_effect=["", "", "", "", preset])
                with patch.dict(module, prompt=answers, confirm=lambda question: True):
                    installer["wizard"](path, True)
                self.assertEqual(tomllib.loads(path.read_text()), dict(tomllib.loads(original), packages=expected))

    def test_editor_and_skip(self):
        with (patch.dict(module, prompt=Mock(side_effect=[None, "", "2"])),
              patch.dict(os.environ, VISUAL='example --wait "two words"'),
              patch("builtins.open") as tty, patch("subprocess.run") as run):
            path = ROOT / "config.example.toml"
            installer["configure"](path, True)
            installer["configure"](path, True)
            run.assert_not_called()
            installer["configure"](path, True)
            self.assertEqual(run.call_args.args[0], ["example", "--wait", "two words", str(path)])
            self.assertIs(run.call_args.kwargs["stdin"], tty.return_value.__enter__.return_value)

    def test_plugin_choices(self):
        for answers, expected in [([b"\n", b"no\n"], []), ([b"Y\n", b"n\n"], ["ponytail"]),
                                  ([b"n\n", b"yes\n"], ["openspec"]),
                                  ([b"yes\n", b"y\n"], ["ponytail", "openspec"])]:
            with self.subTest(answers=answers), patch("sys.stderr"), patch("builtins.open") as tty, \
                    patch("os.tcgetpgrp", return_value=os.getpgrp()), patch("select.select", return_value=([1], [], [])):
                tty.return_value.__enter__.return_value.read.side_effect = answers
                chosen = installer["choose_plugins"]()
            self.assertEqual(chosen, expected)
            text = installer["initial_config"](chosen)
            config = tomllib.loads(text)
            self.assertEqual(list(config.get("plugins", {})), expected)
            for name in {"ponytail", "openspec"} - set(expected):
                self.assertIn(f"# [plugins.{name}]", text)
            agents = config.get("agents", {})
            self.assertEqual(set(agents), {"codex", "opencode", "pi", "dsh"} if expected else set())
            for options in agents.values():
                self.assertEqual(options, {"plugins": expected, "mcp": []})

    def test_plugin_timeouts(self):
        with patch("sys.stderr"), patch("builtins.open") as tty, patch("termios.tcflush"), \
                patch("os.tcgetpgrp", return_value=os.getpgrp()), patch("select.select", return_value=([], [], [])) as wait:
            self.assertEqual(installer["choose_plugins"](), [])
            self.assertEqual([call.args[-1] for call in wait.call_args_list], [60, 60])
            tty.return_value.__enter__.return_value.read.assert_not_called()

    def test_existing_gateway_and_config(self):
        choose = Mock(return_value=[])
        with (tempfile.TemporaryDirectory() as tmp, patch.dict(module, choose_plugins=choose, configure=Mock()),
              patch.dict(host, check_packages=Mock(side_effect=[False, True]), check_runtime=Mock())):
            bindir = Path(tmp) / "bin"
            bindir.mkdir()
            binary = bindir / "sing-box"
            binary.write_text("#!/bin/sh\necho 'sing-box version 1.14.9'\necho 'Tags: with_gvisor'\n")
            binary.chmod(0o755)
            config = Path(tmp) / "config/herdr-box/config.toml"
            installer["install"](bindir, config)
            self.assertEqual(tomllib.loads(config.read_text())["clipboard"], "off")
            self.assertEqual(config.stat().st_mode & 0o777, 0o600)
            config.write_text("# private settings\n")
            installer["install"](bindir, config)
            choose.assert_called_once_with()
            self.assertEqual(config.read_text(), "# private settings\n")
            self.assertEqual((bindir / "herdr-box").read_bytes(), (ROOT / "herdr-box").read_bytes())
            self.assertTrue(os.access(bindir / "herdr-box", os.X_OK))

    @unittest.skipUnless(os.access("/dev/net/tun", os.R_OK | os.W_OK), "requires host TUN access")
    def test_shell_bootstrap_without_git(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            archive = home / "source.tar.gz"
            with tarfile.open(archive, "w:gz") as bundle:
                for name in ("herdr-box", "herdr-host", "herdr-opencode", "herdr-clipboard", "herdr-extensions",
                             "config.example.toml", "install.py"):
                    bundle.add(ROOT / name, "herdr-box-main/" + name)
            curl = home / "curl"
            curl.write_text('#!/bin/sh\nfor dest do :; done\ncp "$HOME/source.tar.gz" "$dest"\n')
            curl.chmod(0o755)
            gateway = home / "sing-box"
            gateway.write_text("#!/bin/sh\necho 'sing-box version 1.14.8'\necho 'Tags: with_gvisor'\n")
            gateway.chmod(0o755)
            env = dict(os.environ, HOME=tmp, XDG_CONFIG_HOME=str(home / ".config"), XDG_RUNTIME_DIR=tmp,
                       PATH=tmp + os.pathsep + os.environ["PATH"])
            result = subprocess.run(["sh"], input=(ROOT / "install.sh").read_bytes(),
                                    cwd=tmp, env=env, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(b"Installation complete.", result.stderr)
            self.assertNotIn(b"Setup wizard", result.stderr)
            self.assertNotIn(b"\x1b", result.stderr)
            for name in ("herdr-box", "herdr-clipboard", "herdr-extensions"):
                binary = home / ".local/bin" / name
                self.assertEqual(binary.read_bytes(), (ROOT / name).read_bytes())
                self.assertTrue(os.access(binary, os.X_OK))
            self.assertEqual((home / ".local/bin/herdr-host").read_bytes(), (ROOT / "herdr-host").read_bytes())
            self.assertEqual((home / ".local/bin/herdr-opencode").read_bytes(), (ROOT / "herdr-opencode").read_bytes())
            expected = tomllib.loads((ROOT / "config.example.toml").read_text())
            if host["missing_tools"]()[1]:
                expected["clipboard"] = "off"
            config = home / ".config/herdr-box/config.toml"
            self.assertEqual(tomllib.loads(config.read_text()), expected)

            # Repair must work even when neither the launcher nor the user's TOML can be parsed.
            launcher = home / ".local/bin/herdr-box"
            launcher.write_text("broken launcher")
            (home / ".local/bin/herdr-host").unlink()
            config.write_text("[broken\n")
            subprocess.run(["sh"], input=(ROOT / "install.sh").read_bytes(), cwd=tmp, env=env,
                           capture_output=True, check=True, timeout=30)
            self.assertEqual(launcher.read_bytes(), (ROOT / "herdr-box").read_bytes())
            self.assertEqual(config.read_text(), "[broken\n")
            subprocess.run([launcher, "--help"], cwd=tmp, env=env, capture_output=True, check=True)
            result = subprocess.run([launcher, "doctor"], cwd=tmp, env=env, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"line 1", result.stderr)

    def test_corrupt_download_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            (stage / "release.tar.gz").write_bytes(b"bad download")
            with patch("platform.machine", return_value="x86_64"), patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0)):
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    host["download_gateway"](stage)
            self.assertFalse((stage / "sing-box").exists())

    def test_gateway_fix_requires_confirmation(self):
        with (tempfile.TemporaryDirectory() as tmp, patch("shutil.which", return_value=None),
              patch.dict(checks, confirm=Mock(return_value=False), download_gateway=Mock())):
            directory = Path(tmp)
            with self.assertRaisesRegex(ValueError, "doctor --fix"):
                host["ensure_gateway"](directory)
            checks["confirm"].assert_not_called()
            with self.assertRaisesRegex(ValueError, "sing-box"):
                host["ensure_gateway"](directory, fix=True)
            checks["download_gateway"].assert_not_called()
            checks["confirm"].return_value = True
            staged = directory / "verified"
            staged.write_text("test")
            checks["download_gateway"].return_value = staged
            binary = host["ensure_gateway"](directory, fix=True)
            self.assertEqual(binary.read_text(), "test")
            with patch.dict(checks, compatible=lambda path: False), self.assertRaisesRegex(ValueError, "Check"):
                host["ensure_gateway"](directory, fix=True)
            checks["download_gateway"].assert_called_once()

    def test_wsl_runtime_directory(self):
        with (tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, XDG_RUNTIME_DIR=""),
              patch("platform.release", return_value="5.15.0-microsoft-standard-WSL2") as release,
              patch.dict(checks, Path=lambda path: Path(tmp) / path.lstrip("/"))):
            root = Path(tmp)
            (root / "tmp").mkdir()
            host["check_platform"]()
            runtime = Path(os.environ["XDG_RUNTIME_DIR"])
            self.assertEqual(runtime.parent, root / "tmp")
            self.assertEqual(runtime.stat().st_mode & 0o777, 0o700)
            os.environ["XDG_RUNTIME_DIR"] = ""
            runtime.chmod(0o755)
            with self.assertRaisesRegex(ValueError, "private"):
                host["check_platform"]()
            runtime.rmdir()
            runtime.symlink_to(root)
            with self.assertRaisesRegex(ValueError, "private"):
                host["check_platform"]()
            release.return_value = "4.4.0-19041-Microsoft"
            with self.assertRaisesRegex(ValueError, "WSL 1"):
                host["check_platform"]()

    def test_wsl_display_and_project(self):
        with (patch.dict(checks, is_wsl=lambda: True), patch.dict(os.environ, {"DISPLAY": ":0"}, clear=True),
              patch.object(Path, "is_socket", return_value=False) as socket, patch("sys.stderr") as err):
            self.assertFalse(host["display_ready"]())
            socket.return_value = True
            self.assertTrue(host["display_ready"]())
            host["check_project"](Path("/home/dev/app"))
            err.write.assert_not_called()
            host["check_project"](Path("/mnt/c/work"))
            self.assertIn("~/projects", str(err.write.call_args_list))
