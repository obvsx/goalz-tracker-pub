"""SKILL.md lint: frontmatter, commands that exist, skill files that exist, the closing line."""
from __future__ import annotations

import io
import os
import re
import unittest
from contextlib import redirect_stdout

from helpers import ROOT

SKILL = os.path.join(ROOT, "SKILL.md")
KNOWN_COMMANDS = {"status", "start", "next", "submit", "finish", "reset", "refresh", "stage", "upgrade",
                  "export", "portfolio", "help", "demo"}


def text():
    with open(SKILL, encoding="utf-8") as f:
        return f.read()


class SkillLintTest(unittest.TestCase):
    def test_frontmatter(self):
        m = re.match(r"^---\n(.*?)\n---\n", text(), re.S)
        self.assertIsNotNone(m)
        fields = dict(line.split(":", 1) for line in m.group(1).splitlines() if ":" in line)
        self.assertEqual(fields["name"].strip(), "goalz-workbook")
        desc = fields["description"]
        for trigger in ("goals file", "results file", "what changed in the goals", "portfolio",
                        "status of all products", "signed", "export"):
            self.assertIn(trigger, desc)

    def test_every_command_exists(self):
        import goalz
        cmds = set(re.findall(r"goalz\.py (\w+)", text()))
        self.assertTrue(cmds)
        self.assertLessEqual(cmds, KNOWN_COMMANDS, cmds - KNOWN_COMMANDS)
        src = open(os.path.join(ROOT, "goalz.py"), encoding="utf-8").read()
        for c in cmds - {"help"}:
            self.assertRegex(src, r'cmd (==|in) \(?"%s"' % c, c)
        self.assertTrue(callable(goalz.help_text))

    def test_step_skills_call_scripts_through_the_kit(self):
        """The user works in their own folder, so every script runs as <kit>/script.py."""
        import glob
        for path in glob.glob(os.path.join(ROOT, "skills", "*.md")):
            body = open(path, encoding="utf-8").read()
            bare = re.findall(r"python3? (?!<kit>/)([\w-]+\.py)", body)
            self.assertEqual(bare, [], os.path.basename(path))
            for script in re.findall(r"python3? <kit>/([\w-]+\.py)", body):
                self.assertTrue(os.path.exists(os.path.join(ROOT, script)), (path, script))

    def test_every_skill_file_exists(self):
        files = set(re.findall(r"skills/[\w-]+\.md", text()))
        self.assertEqual(files, {"skills/parse-plan.md", "skills/parse-facts.md", "skills/capture-issues.md"})
        for f in files:
            self.assertTrue(os.path.exists(os.path.join(ROOT, f)), f)

    def test_closing_line(self):
        self.assertTrue(text().rstrip().endswith(
            "Open `goalz.html` to see the portfolio; every product and version is a tab in it."))

    def test_single_file_is_the_page_named_everywhere(self):
        """goalz.html is the page; the old file names appear only as the --pages option."""
        import glob
        for path in [SKILL, os.path.join(ROOT, "README.md")] + glob.glob(os.path.join(ROOT, "skills", "*.md")):
            body = open(path, encoding="utf-8").read()
            for line in body.splitlines():
                if re.search(r"index\.html|<Product>_<Year>(_plan_P1)?\.html", line):
                    self.assertIn("--pages", body, path)
                    self.assertRegex(line, r"--pages|older separate|separate files|\(`index\.html`", (path, line))
        self.assertIn("goalz.html", text())

    def test_guided_intake(self):
        """SKILL.md leads like a wizard: the intake report, propose-and-confirm, the explicit decision."""
        t = " ".join(text().split())  # wrapped lines read as one
        self.assertIn("## Guided intake", t)
        self.assertIn("goalz.py status <folder> --source <file>", t)
        for word in ("new_workbook", "new_version", "already_imported", "needs_goals_first", "confirm_first",
                     "There is no workbook for Audio 2026 in this folder yet — I will create a new file Audio_2026.xlsx.",
                     "Audio_2026.xlsx exists (P1); this file becomes P2.", "--new", "Right?"):
            self.assertIn(word, t)
        for name, kind in (("parse-plan.md", "--plan"), ("parse-facts.md", "--facts")):
            body = open(os.path.join(ROOT, "skills", name), encoding="utf-8").read()
            sec = body.split("## What you need from the user", 1)[1].split("\n## ", 1)[0]
            self.assertIn("goalz.py status workbooks --source <source> %s" % kind, sec, name)
            self.assertIn("Propose", sec.replace("propos", "Propos"), name)
            self.assertIn("message", sec, name)
            self.assertNotIn("If the user did not say, ask", sec, name)

    def test_intake_command_exists(self):
        src = open(os.path.join(ROOT, "goalz.py"), encoding="utf-8").read()
        self.assertIn('cmd == "status" and "--source" in argv', src)
        self.assertIn("--new", src)

    def test_help_prints_the_routes(self):
        import goalz
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(goalz.main(["help"]), 0)
        out = buf.getvalue()
        for f in ("skills/parse-plan.md", "skills/parse-facts.md", "skills/capture-issues.md"):
            self.assertIn(f, out)
        for cmd in ("portfolio", "export", "stage", "refresh", "upgrade"):
            self.assertIn("goalz.py %s" % cmd, out)
        self.assertIn("goalz.py next", out)
        self.assertIn("goalz.html", out)


if __name__ == "__main__":
    unittest.main()
