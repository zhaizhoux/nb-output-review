import argparse
import json
import os
import stat
import subprocess
import sys
from importlib.resources import files
from pathlib import Path, PurePosixPath

from .review import cells, review


def git(cwd, *args):
    proc = subprocess.run(["git", "--literal-pathspecs", "-C", cwd, *args], capture_output=True)
    if proc.returncode:
        raise ValueError(os.fsdecode(proc.stderr).strip() or "Git command failed")
    return proc.stdout


def repo_path(value):
    path = PurePosixPath(value)
    if not path.parts or path.is_absolute() or ".." in path.parts or "\\" in value or ":" in value:
        raise ValueError("use a repository-relative path with forward slashes")
    return path.as_posix()


def from_git(root, ref, path):
    sha = git(root, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}").strip().decode()
    listing = git(root, "ls-tree", "-z", sha, "--", path)
    if not listing:
        raise ValueError(f"{ref} has no file at {path}; use --base-path for a rename")
    mode, kind, oid = listing.split(b"\t", 1)[0].split()
    if kind != b"blob" or mode not in {b"100644", b"100755"}:
        raise ValueError(f"{path} must be a regular notebook file")
    return git(root, "cat-file", "blob", oid.decode())


def working_bytes(root, name):
    path = root
    for part in PurePosixPath(name).parts:
        path = path / part
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError(f"linked path in working-tree notebook {name}")
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"{name} must be a regular file")
    return path.read_bytes()


def inputs(args):
    if args.mode == "demo":
        example = files("nb_output_review").joinpath("examples")
        return example.joinpath("before.ipynb").read_bytes(), example.joinpath(
            "after.ipynb"
        ).read_bytes()
    if args.mode == "compare":
        return args.before.read_bytes(), args.after.read_bytes()
    root = Path(os.fsdecode(git(".", "rev-parse", "--show-toplevel").removesuffix(b"\n")))
    name = repo_path(args.notebook)
    before = from_git(root, args.base, repo_path(args.base_path or name))
    after = from_git(root, args.head, name) if args.head else working_bytes(root, name)
    return before, after


def render(report):
    print(f"Retained outputs to review: {len(report['findings'])}")
    for row in report["findings"]:
        print(f"  cell {row['cell']}  {row['id']}  {row['reason']}  ({', '.join(row['outputs'])})")
    print(f"Saved cells with a baseline: {report['paired_saved_cells']}")
    if report["unpaired_saved_ids"]:
        print("Saved cells without a baseline: " + ", ".join(report["unpaired_saved_ids"]))


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Review saved notebook outputs after code changes."
    )
    commands = parser.add_subparsers(dest="mode", required=True)
    compare = commands.add_parser("compare", help="compare two saved notebook files")
    compare.add_argument("before", type=Path)
    compare.add_argument("after", type=Path)
    history = commands.add_parser(
        "git", help="compare a committed notebook to a worktree or commit"
    )
    history.add_argument("notebook", help="repository-relative notebook path")
    history.add_argument("--base", default="HEAD", help="baseline commit (default: HEAD)")
    history.add_argument("--head", help="candidate commit (default: working copy)")
    history.add_argument("--base-path", help="old repository-relative path for a renamed notebook")
    demo = commands.add_parser("demo", help="review the bundled expense calculation")
    for sub in (compare, history, demo):
        sub.add_argument("--json", action="store_true", help="emit a machine-readable report")
        sub.add_argument(
            "--fail-on",
            choices=["direct", "any", "never"],
            default="never",
            help="exit 1 when findings meet this threshold (default: never)",
        )
    args = parser.parse_args(argv)
    try:
        before, after = inputs(args)
        report = review(cells(before, "baseline"), cells(after, "candidate"))
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            render(report)
        return int(any(args.fail_on in {"any", row["reason"]} for row in report["findings"]))
    except (ValueError, OSError, RecursionError) as exc:
        print(f"nb-output-review: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
