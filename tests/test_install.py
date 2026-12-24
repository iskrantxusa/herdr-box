import os
from pathlib import Path
import runpy
import subprocess
import tarfile
import tempfile
import tomllib
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
installer = runpy.run_path(str(ROOT / "install.py"))


class InstallerTest(unittest.TestCase):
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
        with tempfile.TemporaryDirectory() as tmp, patch.dict(installer["install"].__globals__, choose_plugins=choose):
            bindir = Path(tmp) / "bin"
            bindir.mkdir()
            binary = bindir / "sing-box"
            binary.write_text("#!/bin/sh\necho 'sing-box version 1.14.9'\necho 'Tags: with_gvisor'\n")
            binary.chmod(0o755)
            config = Path(tmp) / "config/herdr-box/config.toml"
            installer["install"](bindir, config)
            self.assertEqual(config.read_bytes(), (ROOT / "config.example.toml").read_bytes())
            self.assertEqual(config.stat().st_mode & 0o777, 0o600)
            config.write_text("# private settings\n")
            installer["install"](bindir, config)
            choose.assert_called_once_with()
            self.assertEqual(config.read_text(), "# private settings\n")
            self.assertEqual((bindir / "herdr-box").read_bytes(), (ROOT / "herdr-box").read_bytes())
            self.assertTrue(os.access(bindir / "herdr-box", os.X_OK))

    def test_shell_bootstrap_without_git(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            archive = home / "source.tar.gz"
            with tarfile.open(archive, "w:gz") as bundle:
                for name in ("herdr-box", "herdr-clipboard", "herdr-extensions", "config.example.toml", "install.py"):
                    bundle.add(ROOT / name, "herdr-box-main/" + name)
            curl = home / "curl"
            curl.write_text('#!/bin/sh\nfor dest do :; done\ncp "$HOME/source.tar.gz" "$dest"\n')
            curl.chmod(0o755)
            gateway = home / "sing-box"
            gateway.write_text("#!/bin/sh\necho 'sing-box version 1.14.8'\necho 'Tags: with_gvisor'\n")
            gateway.chmod(0o755)
            env = dict(os.environ, HOME=tmp, XDG_CONFIG_HOME=str(home / ".config"),
                       PATH=tmp + os.pathsep + os.environ["PATH"])
            subprocess.run(["sh"], input=(ROOT / "install.sh").read_bytes(),
                           cwd=tmp, env=env, check=True, stderr=subprocess.PIPE, timeout=10)
            for name in ("herdr-box", "herdr-clipboard", "herdr-extensions"):
                binary = home / ".local/bin" / name
                self.assertEqual(binary.read_bytes(), (ROOT / name).read_bytes())
                self.assertTrue(os.access(binary, os.X_OK))
            self.assertEqual((home / ".config/herdr-box/config.toml").read_bytes(),
                             (ROOT / "config.example.toml").read_bytes())

    def test_corrupt_download_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            (stage / "release.tar.gz").write_bytes(b"bad download")
            with patch("platform.machine", return_value="x86_64"), patch("subprocess.run"):
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    installer["download_gateway"](stage)
            self.assertFalse((stage / "sing-box").exists())
