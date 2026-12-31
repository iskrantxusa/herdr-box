import json
import os
from pathlib import Path
import runpy
import tempfile
import tomllib
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
box = runpy.run_path(str(ROOT / "herdr-box"))
ext = runpy.run_path(str(ROOT / "herdr-extensions"))
installer = runpy.run_path(str(ROOT / "install.py"))
ENABLED = tomllib.loads(installer["initial_config"](["ponytail", "openspec"]))


class ExtensionTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.root = base / "herdr-box"
        self.root.mkdir()
        self.homes = {name: base / name for name in ENABLED["agents"]}
        self.enterContext(patch.dict(ext["sync"].__globals__, ROOT=self.root, HOMES=self.homes, BUNDLE=base / "image"))

    def test_selection_and_validation(self):
        self.assertEqual(box["extensions"]({}), ({}, []))
        agents, env = box["extensions"](ENABLED)
        self.assertEqual(env, [])
        self.assertEqual(set(agents), {"codex", "pi", "opencode", "dsh"})
        for options in agents.values():
            self.assertEqual(options["plugins"], ENABLED["plugins"])
            self.assertEqual(options["mcp"], {})
        recipe = box["containerfile"](ENABLED)
        stages = box["build_stages"](recipe, ENABLED, ())
        for plugin in ENABLED["plugins"].values():
            self.assertIn(f"Downloading {plugin['source']}@{plugin['version']}", stages.values())
        self.assertEqual(recipe.count('"--build"'), 2)
        self.assertIn("/usr/local/bin/openspec", recipe)
        self.assertNotIn("/usr/local/bin/openspec", box["containerfile"](dict(ENABLED, agents={})))
        self.assertEqual(recipe, box["containerfile"](dict(ENABLED, agents={"pi": ENABLED["agents"]["pi"]})))
        self.assertNotEqual(recipe, box["containerfile"](dict(ENABLED, agents={})))
        plugins = dict(ENABLED["plugins"])
        plugins["ponytail"] = dict(plugins["ponytail"], version="9.9.9")
        self.assertNotEqual(recipe, box["containerfile"](dict(ENABLED, plugins=plugins)))
        private = dict(ENABLED, agents={"pi": dict(ENABLED["agents"]["pi"], mcp=["private"])},
                       mcp={"private": {"url": "https://private.example", "bearer_token_env": "HERDR_MCP_KEY"}})
        self.assertEqual(recipe, box["containerfile"](private))
        for config in (dict(agents={"other": {}}), dict(agents={"codex": {"plugins": ["missing"]}}),
                       dict(ENABLED, plugins={"ponytail": {"source": "github:../test", "version": "1"}})):
            with self.assertRaises(ValueError):
                box["extensions"](config)
        for item in ({}, {"command": []}, {"url": "file:///tmp/x"}, {"command": ["x"], "url": "https://x"},
                     {"url": "https://user:pass@example.org"}, {"command": ["x"], "env": ["HOME"]}):
            with self.assertRaises(ValueError):
                box["extensions"](dict(agents={"pi": {"mcp": ["test"]}}, mcp={"test": item}))

    def test_mcp_preserves_user_entries_and_never_copies_secrets(self):
        codex = self.homes["codex"] / "config.toml"
        pi = self.homes["pi"] / "mcp.json"
        dsh = self.homes["dsh"] / "profiles/headless/cordis.patch.yml"
        ext["write"](codex, '# keep\n[mcp_servers.manual]\ncommand = "old"\n')
        ext["save"](pi, {"mcpServers": {"manual": {"command": "old"}}})
        ext["write"](dsh, "# keep\n[]\n")
        config = dict(agents={agent: dict(mcp=["tool", "docs"]) for agent in self.homes},
                      mcp=dict(tool=dict(command=["node", "x y"], env=["HERDR_MCP_KEY"]),
                               docs=dict(url="https://example.org", bearer_token_env="HERDR_MCP_KEY")))
        with patch.dict(os.environ, HERDR_MCP_KEY="sentinel-value"), patch("shutil.which", return_value="/bin/x"):
            agents, env = box["extensions"](config)
            self.assertEqual(env, ["HERDR_MCP_KEY"])
            ext["sync"](agents)
            files = [codex, pi, dsh, self.root / "opencode.json"]
            original = [p.read_text() for p in files]
            for content in original:
                self.assertIn("HERDR_MCP_KEY", content)
                self.assertNotIn("sentinel-value", content)
            ext["sync"](agents)
            self.assertEqual(original, [p.read_text() for p in files])
            self.assertIn("manual", tomllib.loads(codex.read_text())["mcp_servers"])
            self.assertIn("manual", json.loads(pi.read_text())["mcpServers"])
            ext["sync"](box["extensions"](dict(agents={agent: {} for agent in self.homes}))[0])
            self.assertEqual(set(tomllib.loads(codex.read_text())["mcp_servers"]), {"manual"})
            self.assertEqual(set(json.loads(pi.read_text())["mcpServers"]), {"manual"})
            self.assertEqual(dsh.read_text(), "# keep\n[]\n")

    def test_cache_upgrade_and_removal(self):
        def fake_npm(*cmd):
            path = Path(cmd[cmd.index("--prefix") + 1]) / "node_modules/example/skills/sample/SKILL.md"
            ext["write"](path, cmd[-1])

        home = self.homes["dsh"]
        ext["write"](home / "skills/manual/SKILL.md", "keep")
        skill = home / "skills/sample/SKILL.md"
        with patch("shutil.which", return_value="/bin/x"), patch.dict(ext["sync"].__globals__, run=fake_npm):
            for version in ("1.0.0", "2.0.0"):
                agents = {"dsh": dict(plugins=dict(sample=dict(source="npm:example", version=version)), mcp={})}
                with self.assertRaisesRegex(ValueError, "herdr-box build"):
                    ext["sync"](agents)
                ext["package"]("npm:example", version, build=True)
                with patch.dict(ext["sync"].__globals__, run=self.fail):
                    ext["sync"](agents)
                    ext["sync"]({"opencode": agents["dsh"]})
                    path, = json.loads((self.root / "opencode.json").read_text())["plugins"]
                    self.assertTrue(Path(path).is_dir())
                    self.assertTrue(Path(path).is_relative_to(self.root / "packages"))
                self.assertEqual(skill.read_text(), "example@" + version)
                with patch.dict(ext["sync"].__globals__, run=self.fail):
                    ext["sync"](agents)
            ext["sync"]({"dsh": dict(plugins={}, mcp={})})
            self.assertFalse(skill.parent.is_symlink())
            self.assertEqual((home / "skills/manual/SKILL.md").read_text(), "keep")
