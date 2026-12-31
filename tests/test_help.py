import io
import os
from pathlib import Path
import re
import runpy
import sys
import unittest
from unittest.mock import patch


box = runpy.run_path(str(Path(__file__).resolve().parents[1] / "herdr-box"))


class HelpTest(unittest.TestCase):
    def cli(self, *args, tty=False, status=0, **env):
        with (patch.dict(os.environ, {"COLUMNS": "80", "TERM": "xterm", **env}, clear=True),
              patch.object(sys, "stdout", io.StringIO()) as out, patch.object(sys, "stderr", io.StringIO()) as err,
              patch.object(out, "isatty", return_value=tty), patch.object(err, "isatty", return_value=not tty),
              self.assertRaises(SystemExit) as exit):
            box["parse_args"](list(args))
        self.assertEqual(exit.exception.code, status)
        self.assertEqual((out if status else err).getvalue(), "")
        return (err if status else out).getvalue()

    def test_overview_and_command_help(self):
        help_text = self.cli("--help")
        self.assertEqual(self.cli("-h"), help_text)
        self.assertEqual(self.cli("help"), help_text)
        intro, examples = help_text.split("━━ Примеры")
        self.assertNotIn("✓", intro)
        self.assertNotIn("━━", examples)
        for name, (options, _) in box["COMMANDS"].items():
            with self.subTest(command=name):
                signature = f"{name} {options}".rstrip()
                self.assertIn(signature, intro)
                page = self.cli(name, "--help")
                self.assertEqual(page, self.cli("help", name))
                self.assertIn(signature, page)
                self.assertIn("✓ herdr-box", page)
                self.assertEqual("--config" in page, name != "list")
        self.assertNotIn("--fix", self.cli("run", "-h"))
        self.assertNotIn("--network", self.cli("update", "-h"))

    def test_examples_match_parser(self):
        for args in [(), *((name,) for name in box["COMMANDS"])]:
            for line in self.cli(*args, "--help").splitlines():
                if not line.startswith(("✓ ", "× ")):
                    continue
                command = line[2:].split("  ", 1)[0].split()
                with self.subTest(command=command):
                    self.assertEqual(command[0], "herdr-box")
                    if line.startswith("×"):
                        self.cli(*command[1:], status=2)
                    else:
                        parsed = box["parse_args"](command[1:])
                        if args:
                            self.assertEqual(parsed.action, args[0])

    def test_color_and_width(self):
        for columns in (32, 48, 80, 120):
            plain = self.cli("--help", COLUMNS=str(columns))
            self.assertLess(max(map(len, plain.splitlines())), columns)
            colored = self.cli("--help", tty=True, COLUMNS=str(columns))
            self.assertEqual(re.sub(r"\033\[[0-9;]+m", "", colored), plain)
            for style in ("38;5;16;48;5;208", "38;5;81", "38;5;82m✓", "38;5;203m×"):
                self.assertIn(style, colored)
        for env in ({"NO_COLOR": ""}, {"TERM": "dumb"}):
            self.assertNotIn("\033", self.cli("--help", tty=True, **env))

    def test_combinations(self):
        parse = box["parse_args"]
        self.assertEqual(parse([]).action, "run")
        self.assertEqual(parse(["--network", "proxy"]).action, "run")
        self.assertTrue(parse(["doctor", "--network", "tunnel", "--fix"]).fix)
        for name in box["AGENTS"]:
            self.assertEqual(parse(["update", "-v", name]).agent, name)
        for args in ("logs --all", "build --network tunnel", "doctor --dry-run", "update",
                     "clean --all", "update other", "run codex", "run --network auto", "--bad"):
            error = self.cli(*args.split(), status=2)
            self.assertIn("38;5;203m×", error)
            self.assertIn("herdr-box --help", error)
            self.assertNotIn("\033", self.cli(*args.split(), status=2, tty=True))
