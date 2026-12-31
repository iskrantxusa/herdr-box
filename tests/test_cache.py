import runpy
import subprocess as sp
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

box = runpy.run_path(str(Path(__file__).resolve().parents[1] / "herdr-box"))
module = box["image"].__globals__


def record(i):
    return dict(Id=f"{i:064x}", RepoTags=[f"localhost/herdr-box:{i:024x}"], Size=200, Created=i)


class CacheTest(unittest.TestCase):
    def test_compact_recipes(self):
        compact = box["compact_recipe"]
        self.assertIn("cache clean", compact("codex", "npm install -g @openai/codex"))
        self.assertIn("--omit=optional", compact("opencode", "npm install -g @opencode/cli@2"))
        self.assertEqual(compact("opencode", "echo custom"), "echo custom")

    def test_protection(self):
        items = [record(i) for i in range(9)]
        items[0]["RepoTags"] = ["localhost/other:latest"]
        items[1]["Containers"] = 1
        items[2]["RepoTags"].append("elsewhere:latest")
        items[3]["RepoTags"] = ["localhost/herdr-box:manual"]
        rows = box["cache_plan"](items, {items[4]["Id"]}, set(items[5]["RepoTags"]), 2)
        self.assertEqual([row[1] for row in rows if not row[-1]], [items[6]["Id"]])
        self.assertEqual(len(rows), 7)

    def test_sibling_configs_and_settings(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", XDG_CONFIG_HOME=tmp):
            path = Path(tmp) / "config.toml"
            (path.parent / "other.toml").write_text('[install]\ncustom="true"')
            tags = box["protected_tags"]({"install": {}}, path)
            self.assertEqual(len(tags), 2)
            self.assertIn(box["image_tag"]({"install": {"custom": "true"}}), tags)
        for settings in ({"enabled": 1}, {"keep_images": False}, {"keep_images": 0}):
            with self.assertRaises(ValueError):
                box["cleanup_settings"]({"cleanup": settings})

    def test_shared_layers(self):
        trees = ["ID: aa Size: 1GB\nID: bb Size: 5MB", "ID: aa Size: 1GB\nID: cc Size: 3MB"]
        with patch.object(sp, "check_output", side_effect=trees):
            self.assertEqual(box["estimate_space"]([record(1), record(2)], {record(1)["Id"]}), 5000000)

    def test_preview_cancel_and_recheck(self):
        row = ("tag", "id", 1, "")
        inventory = Mock(return_value=([], [row]))
        with (patch.dict(module, inventory=inventory), patch.object(sp, "run") as run,
              patch.object(sp, "check_output", return_value="/tmp"), patch("builtins.print"),
              patch.dict(box["HOST"], confirm=lambda _: False)):
            box["clean_images"]({}, None, preview=True)
            box["clean_images"]({}, None)
            inventory.side_effect = [([], [row]), ([], [(*row[:3], "container")])]
            box["clean_images"]({}, None, automatic=True)
            run.assert_not_called()

    def test_busy_parent_after_untag(self):
        row = ("tag", "id", 1, "")
        with (patch.dict(module, inventory=lambda *args: ([], [row])),
              patch.object(sp, "check_output", return_value="/tmp"), patch("builtins.print"),
              patch.object(sp, "run") as run):
            failed = sp.CompletedProcess([], 1, stderr="busy")
            run.side_effect = [failed, failed]
            box["clean_images"]({}, None, automatic=True)
            self.assertEqual(run.call_args.args[0][-2:], ["exists", "tag"])
            run.side_effect = [failed, sp.CompletedProcess([], 0)]
            with self.assertRaises(RuntimeError):
                box["clean_images"]({}, None, automatic=True)

    def test_cleanup_follows_success_only(self):
        clean = Mock()
        config = {"install": {}}
        build = Mock(side_effect=RuntimeError("build failed"))
        with patch.dict(module, clean_images=clean, build_image=build), patch.object(sp, "run") as run:
            run.return_value.returncode = 1
            with tempfile.TemporaryDirectory() as tmp, self.assertRaises(RuntimeError):
                box["image"](config, Path(tmp), True, config_path=Path("cfg"))
            clean.assert_not_called()
            build.side_effect = None
            run.return_value.returncode = 0
            for enabled in (False, True):
                with tempfile.TemporaryDirectory() as tmp:
                    box["image"](dict(config, cleanup={"enabled": enabled}), Path(tmp), True, config_path=Path("cfg"))
                self.assertEqual(clean.call_count, int(enabled))
