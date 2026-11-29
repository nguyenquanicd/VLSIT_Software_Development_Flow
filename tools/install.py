"""Install the SDD flow into a project, or the skills into your user folders.

Project install (-t / --target):
    <target>/.claude/skills/  <target>/.agents/skills/  <target>/.dsh/skills/   the four skills
    <target>/.sdf/flow.py, sdf_scan.py, constitution.md, templates/              the flow itself
User install (--user):
    ~/.claude/skills/  ~/.agents/skills/  ~/.dsh/skills/                         skills only;
    then add the flow to each project with:  install.py --target <project> --flow-only

The skills tell the agent to run `python .sdf/flow.py ...`, so install the skills
and the flow together. An existing folder or file is skipped unless --force is given.

  python tools/install.py --target /path/to/project
  python tools/install.py --target /path/to/project --tool claude
  python tools/install.py --user
  python tools/install.py --target /path/to/project --flow-only

Cross-platform (Windows, Linux, macOS), standard library only.
Author: Nguyen Quan (https://github.com/nguyenquanicd) - VLSIT Software Development Flow, Apache License 2.0
"""
from __future__ import annotations

import argparse
import filecmp
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TREES = {
    "claude": ".claude/skills",
    "codex": ".agents/skills",
    "dsh": ".dsh/skills",
}
FLOW_FILES = ["flow.py", "sdf_scan.py", "constitution.md"]
FLOW_DIRS = ["templates"]


def _copy_tree(src: Path, dst: Path, force: bool, out) -> None:
    if dst.exists():
        if not force:
            out(f"skipped (exists): {dst}   (use --force to replace)")
            return
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    out(f"installed: {dst}")


def install_skills(base: Path, tools: list[str], force: bool, out=print) -> None:
    for tool in tools:
        rel = TREES[tool]
        src = ROOT / rel
        dst = base / rel
        if not src.is_dir():
            raise SystemExit(f"Source not found: {src} (run tools/sync_skills.py first)")
        dst.mkdir(parents=True, exist_ok=True)
        for skill in sorted(p for p in src.iterdir() if p.is_dir() and p.name.startswith("vlsit-sdf-")):
            _copy_tree(skill, dst / skill.name, force, out)
        # The skills were renamed from sdf-* to vlsit-sdf-*: point out leftovers of the old names.
        former = sorted(p.name for p in dst.iterdir() if p.is_dir() and p.name.startswith("sdf-"))
        if former:
            out(f"NOTICE: folders with the former names exist in {dst}: {', '.join(former)}. "
                "Delete them so that each skill appears only once.")


def install_flow(project: Path, force: bool, out=print) -> None:
    target = project / ".sdf"
    target.mkdir(parents=True, exist_ok=True)
    for name in FLOW_FILES:
        src, dst = ROOT / name, target / name
        if dst.exists() and not force and not filecmp.cmp(src, dst, shallow=False):
            out(f"skipped (differs): {dst}   (use --force to replace)")
            continue
        shutil.copy2(src, dst)
        out(f"installed: {dst}")
    for name in FLOW_DIRS:
        _copy_tree(ROOT / name, target / name, force, out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("-t", "--target", help="project folder")
    parser.add_argument("--user", action="store_true", help="install the skills into your home folder")
    parser.add_argument("--tool", choices=[*TREES, "all"], default="all")
    parser.add_argument("--force", action="store_true", help="replace what already exists")
    parser.add_argument("--flow-only", action="store_true", help="install only .sdf/ (needs --target)")
    parser.add_argument("--skills-only", action="store_true", help="install only the skills")
    args = parser.parse_args(argv)

    if args.user == bool(args.target):
        parser.error("give exactly one of --target <project folder> or --user")
    if args.user and args.flow_only:
        parser.error("--flow-only needs --target")
    tools = list(TREES) if args.tool == "all" else [args.tool]

    if args.user:
        install_skills(Path.home(), tools, args.force)
        print("Done. Skills are installed for your user. In each project also run: "
              "python tools/install.py --target <project> --flow-only")
        return 0

    project = Path(args.target)
    if not project.is_dir():
        parser.error(f"target folder not found: {project}")
    project = project.resolve()
    if not args.flow_only:
        install_skills(project, tools, args.force)
    if not args.skills_only:
        install_flow(project, args.force)
    print("Done. In Claude Code, Codex or DeepSeek Harness use /skills (restart the agent if a new skill "
          "does not appear). Then, in the project root, start the flow with: python .sdf/flow.py init")
    return 0


if __name__ == "__main__":
    sys.exit(main())
