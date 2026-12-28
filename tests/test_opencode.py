import json
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

state = runpy.run_path(str(Path(__file__).resolve().parents[1] / "herdr-opencode"))


class OpenCodeTest(unittest.TestCase):
    def test_concurrent_edits(self):
        a, b, c = [dict(providerID="demo", modelID=k) for k in "abc"]
        base = dict(favorite=[a], recent=[a], variant={"a": "low"})
        one = dict(favorite=[b], recent=[b, a], variant={"a": "high"})
        two = dict(favorite=[c, a], recent=[c, a], variant={"a": "low", "c": "high"})
        merged = state["merge"](base, two, state["merge"](base, one, base))
        self.assertEqual(merged, dict(favorite=[c, b], recent=[c, b, a], variant={"a": "high", "c": "high"}))
        self.assertEqual(state["merge"](base, base, merged), merged)

    def test_import_restore_and_remove(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, HOME=tmp, XDG_STATE_HOME=""):
            root = Path(tmp)
            local = root / ".local/state/opencode"
            project = root / ".config/herdr/opencode-state"
            local.mkdir(parents=True)
            data = {"favorite": [{"providerID": "demo", "modelID": "test"}]}
            (local / "model.json").write_text(json.dumps(data))
            for name in (*state["PROJECT_FILES"], "service.json", "locks", "pty"):
                (local / name).write_text("test")
            state["sync"]("import")
            self.assertEqual(set(p.name for p in project.iterdir()), set(state["PROJECT_FILES"]))
            local.rename(root / "old")
            state["sync"]("restore")
            self.assertEqual(state["read"](local / "model.json"), data)
            self.assertFalse((local / "service.json").exists())
            (local / "model.json").write_text('{"favorite":[]}')
            (local / "session.json").unlink()
            state["sync"]("save")
            self.assertFalse((project / "session.json").exists())
            self.assertEqual(state["read"](root / ".config/herdr-box/opencode/model.json")["favorite"], [])
