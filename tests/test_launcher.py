import os
from pathlib import Path
import runpy
import subprocess as sp
import tempfile
import tomllib
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
box = runpy.run_path(str(ROOT / "herdr-box"))
DEFAULT = tomllib.loads((ROOT / "config.example.toml").read_text())


class LauncherTest(unittest.TestCase):
    def test_bad_rules(self):
        for value in ("*.example.com:443", "bad:0", "[fd00::1]:65536", "127.0.0.1", "a,b:2", ""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                box["gateway"](dict(DEFAULT, direct_allow=[value]), "/ns", [])

    def test_bad_proxy(self):
        for url in ("direct://host:80", "socks5://host:0", "http://host:abc", "https://host:443/x"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                box["proxy_outbound"](url)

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
