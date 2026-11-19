#!/usr/bin/env python3
"""
Tests for .claude/hooks/read-db.py.

Usage:
    python3 tests/test_read_db.py
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / ".claude" / "hooks" / "read-db.py"


def clean_env(**extra):
    """Subprocess env without Fluent/Claude path overrides, so a learner's
    FLUENT_DATA_DIR / FLUENT_RESULTS_DIR / CLAUDE_PROJECT_DIR can never point
    a test at real data."""
    env = {k: v for k, v in os.environ.items()
           if k not in ("FLUENT_DATA_DIR", "FLUENT_RESULTS_DIR", "CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT")}
    env.update(extra)
    return env


# All in the past so they are due regardless of when the test runs.
ITEMS = {
    "low_old":       {"priority": "low",      "due_date": "2020-01-01"},
    "high_new":      {"priority": "high",     "due_date": "2020-03-01"},
    "high_old":      {"priority": "high",     "due_date": "2020-02-01"},
    "critical":      {"priority": "critical", "due_date": "2020-03-01"},
    "no_priority":   {"due_date": "2020-01-01"},
    "not_due":       {"priority": "critical", "due_date": "2999-01-01"},
}


class ReadDbTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fluent-test-"))
        data = self.tmp / "data"
        data.mkdir()
        (data / "learner-profile.json").write_text(json.dumps({
            "learner": {"name": "Test"}, "last_updated": "2020-01-01",
            "current_streak_days": 4}))
        items = json.loads(json.dumps(ITEMS))
        items["critical"]["review_history"] = [{"date": f"2020-0{n}-01", "quality": 2} for n in range(1, 6)]
        (data / "spaced-repetition.json").write_text(json.dumps({
            "items": items, "daily_limits": {"review_items_per_day": 3}}))
        (data / "mistakes-db.json").write_text(json.dumps({"error_patterns": {
            "critical": {"category": "grammar", "frequency": 4, "next_review": "x",
                         "examples": [{"incorrect": str(n)} for n in range(5)]}}}))
        for name in ("progress-db", "mastery-db", "session-log"):
            (data / f"{name}.json").write_text("{}")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self, *args, **env):
        proc = subprocess.run(["python3", str(SCRIPT), *args], cwd=str(self.tmp),
                              capture_output=True, env=clean_env(**env))
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        return json.loads(proc.stdout.decode("utf-8"))

    def test_due_items_sorted_by_priority_then_overdue(self):
        out = self._run()
        expected = ["critical", "high_old", "high_new", "no_priority", "low_old"]
        self.assertEqual(out["computed"]["due_review_items"], expected)
        self.assertEqual(out["databases"]["spaced_repetition"]["review_queue"]["today"], expected)

    def test_due_mode_is_compact_and_capped(self):
        out = self._run("--due")
        self.assertNotIn("databases", out)
        self.assertEqual(out["computed"]["due_reviews_count"], 5)
        self.assertEqual(out["computed"]["due_items_shown"], 3)  # daily limit
        self.assertEqual(list(out["due_items"]), ["critical", "high_old", "high_new"])
        self.assertEqual(out["learner"]["name"], "Test")
        self.assertEqual(out["learner"]["current_streak_days"], 4)
        self.assertEqual(out["upcoming"], {"tomorrow": 0, "this_week": 0, "later": 1})

        crit = out["due_items"]["critical"]
        self.assertEqual(len(crit["review_history"]), 3)
        self.assertEqual(crit["review_history"][-1]["date"], "2020-05-01")
        self.assertEqual([e["incorrect"] for e in crit["mistake"]["examples"]], ["3", "4"])
        self.assertNotIn("next_review", crit["mistake"])
        self.assertEqual(crit["mistake"]["frequency"], 4)
        self.assertNotIn("mistake", out["due_items"]["high_old"])

    def test_due_mode_caps_by_rounds(self):
        # Four de/het nouns form one round, so a limit of 2 slots shows 5 items.
        items = {f"article_de_het_{w}": {"priority": "high", "due_date": "2020-01-01"}
                 for w in ("huis", "werk", "boter", "kaas")}
        items["solo"] = {"priority": "critical", "due_date": "2020-01-01"}
        items["solo2"] = {"priority": "low", "due_date": "2020-01-01"}
        (self.tmp / "data" / "spaced-repetition.json").write_text(json.dumps({
            "items": items, "daily_limits": {"review_items_per_day": 2}}))
        out = self._run("--due")
        self.assertEqual(out["rounds"], [
            {"group": None, "items": ["solo"]},
            {"group": "article_gender", "items": [f"article_de_het_{w}" for w in ("huis", "werk", "boter", "kaas")]},
        ])
        self.assertEqual(out["computed"]["due_items_shown"], 5)
        self.assertEqual(len(out["computed"]["due_rounds"]), 3)
        self.assertNotIn("solo2", out["due_items"])

    def test_paths_default_to_cwd(self):
        out = self._run()
        self.assertEqual(Path(out["computed"]["data_dir"]), (self.tmp / "data").resolve())
        self.assertEqual(Path(out["computed"]["results_dir"]), (self.tmp / "results").resolve())

    def test_results_dir_follows_project_dir(self):
        project = self.tmp / "project"
        out = self._run(CLAUDE_PROJECT_DIR=str(project))
        self.assertEqual(Path(out["computed"]["results_dir"]), (project / "results").resolve())

    def test_env_overrides_paths(self):
        shutil.copytree(self.tmp / "data", self.tmp / "vault" / "data")
        out = self._run("--due", FLUENT_DATA_DIR=str(self.tmp / "vault" / "data"),
                        FLUENT_RESULTS_DIR=str(self.tmp / "vault" / "results"))
        self.assertEqual(Path(out["computed"]["data_dir"]), (self.tmp / "vault" / "data").resolve())
        self.assertEqual(Path(out["computed"]["results_dir"]), (self.tmp / "vault" / "results").resolve())


if __name__ == "__main__":
    unittest.main()
