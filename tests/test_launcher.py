import io
import json
import os
from pathlib import Path
import runpy
import subprocess as sp
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
box = runpy.run_path(str(ROOT / "herdr-box"))
DEFAULT = tomllib.loads((ROOT / "config.example.toml").read_text())


class LauncherTest(unittest.TestCase):
    def test_clipboard_bridge_disables_when_tools_missing(self):
        clip = runpy.run_path(str(ROOT / "herdr-clipboard"))
        with patch.dict(os.environ, {"VTE_VERSION": ""}), \
                patch("shutil.which", side_effect=lambda name: None if name == "xclip" else "/usr/bin/" + name):
            self.assertEqual(clip["missing"]("manual"), ["xclip"])
        with patch("shutil.which", return_value="/usr/bin/mock"), \
                patch("importlib.util.find_spec", return_value=None):
            self.assertEqual(clip["missing"]("shared"), ["python3-xlib"])
        err = io.StringIO()
        with patch.object(sys.stdin, "isatty", return_value=True), \
                patch.dict(os.environ, {"DISPLAY": ":0", "VTE_VERSION": ""}), \
                patch("shutil.which", side_effect=lambda name: None if name == "xclip" else "/usr/bin/" + name), \
                patch("sys.stderr", err):
            self.assertFalse(box["bridge_mode"]("manual"))
            self.assertIn("xclip", err.getvalue())
        with patch.object(sys.stdin, "isatty", return_value=True), \
                patch.dict(os.environ, {"DISPLAY": ":0", "VTE_VERSION": ""}), \
                patch("shutil.which", return_value="/usr/bin/mock"), \
                patch("importlib.util.find_spec", return_value=object()):
            self.assertTrue(box["bridge_mode"]("manual"))

    def test_manual_clipboard_in_vte_without_xlib(self):
        with patch.dict(os.environ, {"DISPLAY": ":0", "VTE_VERSION": "7200"}, clear=True), \
                patch.object(sys.stdin, "isatty", return_value=True), \
                patch("shutil.which", return_value="/usr/bin/mock"), \
                patch("importlib.util.find_spec", return_value=None), \
                patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertFalse(box["bridge_mode"]("manual"))
            self.assertIn("python3-xlib", err.getvalue())
            os.environ["TMUX"] = "test"
            self.assertTrue(box["bridge_mode"]("manual"))

    def test_setup_retries_and_caches_success_per_profile(self):
        recipes = {"prompt": 'read -r answer; test "$answer" = yes'}
        self.assertEqual(box["containerfile"](DEFAULT), box["containerfile"](dict(DEFAULT, setup=recipes)))
        with tempfile.TemporaryDirectory() as home:
            def run(answer):
                return sp.run(["/usr/bin/python3", "-I", "-c", box["SETUP"], json.dumps(recipes)],
                              cwd=home, env=dict(os.environ, HOME=home), input=answer + "\n",
                              text=True, capture_output=True)

            self.assertNotEqual(run("no").returncode, 0)
            self.assertIn("setup prompt", run("yes").stdout)
            self.assertEqual(run("no").returncode, 0)
            recipes["prompt"] = "false | true"
            self.assertNotEqual(run("yes").returncode, 0)

    def test_shell_and_user_install(self):
        build = box["containerfile"]
        self.assertEqual(build(DEFAULT), build(dict(install=DEFAULT["install"])))
        config = dict(DEFAULT, shell="zsh", packages=["fzf"],
                      install_user={"one": "cd ~\necho ok | cat", "two": "pwd"})
        recipe = build(config)
        self.assertLess(recipe.index("fzf zsh"), recipe.index("USER node"))
        self.assertIn("WORKDIR /home/node", recipe)
        self.assertIn('"/bin/bash", "-eo", "pipefail", "-c"', recipe)
        self.assertLess(recipe.index("cd ~\\necho ok"), recipe.index('"pwd"'))
        for bad in (dict(shell="fish"), dict(packages=["x;id"]), dict(packages=["--help"]),
                    dict(install_user={"bad": ""})):
            with self.assertRaises(ValueError):
                build(dict(DEFAULT, **bad))

    def test_gateway_tail(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "gateway.log"
            log.touch()
            self.assertEqual(box["gateway_tail"](log), "")
            log.write_bytes(b"old\n" * 20000 + b"\x1b[31mWARN\x1b[0m\nlast\x07\n")
            self.assertEqual(box["gateway_tail"](log, 2), "WARN\nlast")
            self.assertEqual(len(box["gateway_tail"](log).splitlines()), 100)

    def test_bad_rules(self):
        for value in ("*.example.com:443", "bad:0", "[fd00::1]:65536", "127.0.0.1", "a,b:2", ""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                box["gateway"](dict(DEFAULT, direct_allow=[value]), "/ns", [])

    def test_bad_proxy(self):
        for url in ("direct://host:80", "socks5://host:0", "http://host:abc", "https://host:443/x"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                box["proxy_outbound"](url)

    def test_tunnel(self):
        config = dict(DEFAULT, network="tunnel", tunnel_ip="10.8.0.2")
        interfaces = [dict(ifname="vpn0", flags=["UP"],
                           addr_info=[dict(local="10.8.0.2", prefixlen=30)])]
        with patch.object(sp, "run") as route:
            route.return_value = sp.CompletedProcess([], 0, b'[{"dev":"vpn0"}]')
            policy = box["gateway"](config, "/ns", interfaces)
            route.return_value = sp.CompletedProcess([], 0, b'[{"dev":"eth0"}]')
            with self.assertRaisesRegex(ValueError, "vpn0"):
                box["gateway"](config, "/ns", interfaces)
        upstream = policy["outbounds"][0]
        self.assertEqual(upstream["inet4_bind_address"], "10.8.0.2")
        self.assertEqual(upstream["bind_interface"], "vpn0")
        self.assertEqual(policy["route"]["final"], "tunnel")
        self.assertEqual(policy["dns"]["servers"][0]["detour"], "tunnel")
        self.assertNotIn("127.0.0.1", str(policy))
        self.assertIn(dict(ip_version=6, action="reject"), policy["route"]["rules"])
        self.assertEqual(box["containerfile"](config), box["containerfile"](DEFAULT))

    def test_invalid_or_unavailable_tunnel(self):
        for value in (None, 1, "eth0", "0.0.0.0", "127.0.0.1", "ff00::1", "10.8.0.2"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "tunnel_ip"):
                box["gateway"](dict(network="tunnel", tunnel_ip=value), "/ns", [])
        with self.assertRaisesRegex(ValueError, "network"):
            box["gateway"](dict(DEFAULT, network="unknown"), "/ns", [])
        legacy = box["gateway"](dict(proxy=DEFAULT["proxy"]), "/ns", [])
        self.assertEqual(legacy["route"]["final"], "proxy")

    def test_build_context(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(sp, "run") as run:
            run.return_value.returncode = 1
            context = Path(tmp)
            tag = box["image"](DEFAULT, context, False)
            recipe = (context / "build/Containerfile").read_text()
            self.assertEqual(list((context / "build").iterdir()), [context / "build/Containerfile"])
            self.assertNotIn(DEFAULT["proxy"], recipe)
            self.assertLess(recipe.index("herdrdev/herdr"), recipe.index("@openai/codex"))
            self.assertLess(recipe.index("@openai/codex"), recipe.index("@opencode/cli@2"))
            self.assertNotIn("opencode-ai", recipe)
            run.return_value.returncode = 0
            self.assertEqual(tag, box["image"](dict(DEFAULT, proxy="http://host:80"), context, False))
            self.assertNotEqual(tag, box["image"](dict(DEFAULT, install={}), context, False))

    def test_config_cannot_come_from_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            (workspace / "config.toml").write_text((ROOT / "config.example.toml").read_text())
            result = sp.run([str(ROOT / "herdr-box"), "--config", "config.toml"], cwd=workspace,
                            env=dict(os.environ, XDG_RUNTIME_DIR="/run"), capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("вне проекта", result.stderr)


if __name__ == "__main__":
    unittest.main()
