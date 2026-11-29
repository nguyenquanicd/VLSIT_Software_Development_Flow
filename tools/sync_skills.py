"""Mirror the skills from .claude/skills (source of truth, read by Claude Code)
into .agents/skills (read by OpenAI Codex) and .dsh/skills (read by DeepSeek Harness).

All three agents use the same skill layout - a folder holding SKILL.md plus
supporting files - but look in different places. The skills are written to be
tool-neutral (frontmatter limited to name and description), so the copies are exact.
Edit only .claude/skills, then run this script.

  python tools/sync_skills.py            copy and report what changed
  python tools/sync_skills.py --check    change nothing; exit 1 if out of sync
  python tools/sync_skills.py --prune    also delete files that exist only in a target

Cross-platform (Windows, Linux, macOS), standard library only.
Author: Nguyen Quan (https://github.com/nguyenquanicd) - VLSIT Software Development Flow, Apache License 2.0
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / ".claude" / "skills"
TARGETS = [
    (".agents/skills (Codex)", ROOT / ".agents" / "skills"),
    (".dsh/skills (DeepSeek)", ROOT / ".dsh" / "skills"),
]


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _files(base: Path) -> list[Path]:
    return sorted(p.relative_to(base) for p in base.rglob("*") if p.is_file())


def sync(check: bool = False, prune: bool = False, out=print) -> int:
    """Return the number of out-of-sync files (changed + extra when pruning)."""
    if not SOURCE.is_dir():
        raise SystemExit(f"Source folder not found: {SOURCE}")
    source_files = _files(SOURCE)
    total = 0
    for label, target in TARGETS:
        changed = [rel for rel in source_files
                   if not (target / rel).is_file() or _digest(target / rel) != _digest(SOURCE / rel)]
        extra = [rel for rel in (_files(target) if target.is_dir() else [])
                 if not (SOURCE / rel).is_file()]
        for rel in changed:
            out(f"{label}: {'out of sync' if check else 'copied'}: {rel.as_posix()}")
            if not check:
                (target / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(SOURCE / rel, target / rel)
        for rel in extra:
            if prune and not check:
                (target / rel).unlink()
                out(f"{label}: removed (only in target): {rel.as_posix()}")
            else:
                out(f"{label}: only in target ({'pruned with --prune' if not check else 'extra'}): "
                    f"{rel.as_posix()}")
        if not changed and not (extra and (prune or check)):
            out(f"{label} is in sync with .claude/skills.")
        total += len(changed) + (len(extra) if (check or prune) else 0)
    return total


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="change nothing; exit 1 if out of sync")
    parser.add_argument("--prune", action="store_true", help="delete files that exist only in a target")
    args = parser.parse_args(argv)
    problems = sync(check=args.check, prune=args.prune)
    return 1 if (args.check and problems) else 0


if __name__ == "__main__":
    sys.exit(main())
