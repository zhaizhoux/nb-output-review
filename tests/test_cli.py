import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from nb_output_review.cli import repo_path

PACKAGE = Path(__file__).resolve().parents[1]
EXAMPLES = PACKAGE / "nb_output_review/examples"


def cli(cwd, *args):
    return subprocess.run(
        [sys.executable, "-m", "nb_output_review.cli", *args],
        cwd=cwd,
        env={**os.environ, "PYTHONPATH": str(PACKAGE)},
        capture_output=True,
        text=True,
    )


class CliTests(unittest.TestCase):
    def test_demo_and_gate(self):
        for flag, status in [("direct", 1), ("any", 1), ("never", 0)]:
            result = cli(PACKAGE, "demo", "--json", "--fail-on", flag)
            self.assertEqual(result.returncode, status, result.stderr)
            self.assertEqual(
                [r["reason"] for r in json.loads(result.stdout)["findings"]], ["direct", "upstream"]
            )

    def test_git_between_commits_and_worktree_with_rename(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)

            def git(*args):
                return subprocess.check_output(
                    [
                        "git",
                        "-C",
                        root,
                        "-c",
                        "user.name=Demo",
                        "-c",
                        "user.email=demo@example.invalid",
                        "-c",
                        "commit.gpgSign=false",
                        "-c",
                        "core.hooksPath=disabled-test-hooks",
                        *args,
                    ],
                    stderr=subprocess.PIPE,
                )

            git("init", "--template=")
            old = root / "résumé [1].ipynb"
            old.write_bytes((EXAMPLES / "before.ipynb").read_bytes())
            git("add", "--", ".")
            git("commit", "-m", "Baseline")
            base = git("rev-parse", "HEAD").decode().strip()
            new = root / "edited.ipynb"
            old.rename(new)
            new.write_bytes((EXAMPLES / "after.ipynb").read_bytes())
            args = ("git", new.name, "--base", base, "--base-path", old.name, "--json")
            live = cli(root, *args)
            self.assertEqual(live.returncode, 0, live.stderr)
            self.assertEqual(len(json.loads(live.stdout)["findings"]), 2)
            git("add", "-A")
            git("commit", "-m", "Edit")
            new.write_bytes(b"not a notebook")
            head = cli(root, *args, "--head", "HEAD")
            self.assertEqual(head.returncode, 0, head.stderr)
            self.assertEqual(head.stdout, live.stdout)
            self.assertEqual(cli(root, *args).returncode, 2)

    def test_compare_and_bad_path(self):
        same = cli(
            PACKAGE,
            "compare",
            EXAMPLES / "before.ipynb",
            EXAMPLES / "before.ipynb",
            "--fail-on",
            "any",
            "--json",
        )
        self.assertEqual(same.returncode, 0, same.stderr)
        self.assertEqual(json.loads(same.stdout)["findings"], [])
        bad = cli(PACKAGE, "compare", EXAMPLES / "absent.ipynb", EXAMPLES / "after.ipynb")
        self.assertEqual((bad.returncode, bad.stdout), (2, ""))
        for path in ("", "../a", "/a", "C:/a"):
            with self.assertRaises(ValueError):
                repo_path(path)
