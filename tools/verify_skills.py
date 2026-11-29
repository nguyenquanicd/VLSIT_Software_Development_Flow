"""Verify the SDD flow repo.

Checks: the four skills in all three trees (byte-identical), valid frontmatter,
flow.py and sdf_scan.py compile, every `flow.py` command shown in the skills and the
README exists with the options used, the constitution carries its rules, the templates
carry their required headings, the installer sources exist, and the test suite passes.

  python tools/verify_skills.py
  python tools/verify_skills.py --skip-tests

Exit code 0 when every check passes, 1 otherwise. Cross-platform, standard library only.
Author: Nguyen Quan (https://github.com/nguyenquanicd) - VLSIT Software Development Flow, Apache License 2.0
"""
from __future__ import annotations

import argparse
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ACTIVE = ["vlsit-sdf-specify", "vlsit-sdf-plan", "vlsit-sdf-implement", "vlsit-sdf-verify"]
TREES = [".claude/skills", ".agents/skills", ".dsh/skills"]
CONSTITUTION_KEYWORDS = ["single source of truth", "NOT MEASURED", "rebuild from scratch",
                         "Decision taxonomy", "Only the human approves"]
SPEC_HEADINGS = ["Requirements", "Non-functional", "Constraints", "Deliverables", "Priorities"]

# `python flow.py <cmd> ...` or `python .sdf/flow.py <cmd> ...` in markdown
COMMAND_RE = re.compile(r"python\s+(?:\S*/)?flow\.py\s+([a-z][a-z-]*)([^\n`]*)")


class Report:
    def __init__(self) -> None:
        self.fails: list[str] = []
        self.checks = 0

    def ok(self, message: str) -> None:
        self.checks += 1
        print(f"PASS  {message}")

    def fail(self, message: str) -> None:
        self.checks += 1
        self.fails.append(message)
        print(f"FAIL  {message}")


def _load_flow():
    spec = importlib.util.spec_from_file_location("sdf_flow_under_check", ROOT / "flow.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def _subcommands(flow) -> dict[str, set[str]]:
    parser = flow.build_parser()
    action = next(a for a in parser._actions if a.__class__.__name__ == "_SubParsersAction")
    return {name: {opt for a in sp._actions for opt in a.option_strings}
            for name, sp in action.choices.items()}


def check_trees(r: Report) -> None:
    for tree in TREES:
        d = ROOT / tree
        if not d.is_dir():
            r.fail(f"{tree} does not exist")
            continue
        names = sorted(p.name for p in d.iterdir() if p.is_dir() and p.name.startswith("vlsit-sdf-"))
        missing = [n for n in ACTIVE if n not in names]
        extra = [n for n in names if n not in ACTIVE]
        if missing:
            r.fail(f"{tree} is missing: {', '.join(missing)}")
        elif extra:
            r.fail(f"{tree} has unexpected skills: {', '.join(extra)}")
        else:
            r.ok(f"{tree} holds the four skills")
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import sync_skills
        lines: list[str] = []
        problems = sync_skills.sync(check=True, out=lines.append)
    finally:
        sys.path.pop(0)
    if problems == 0:
        r.ok(".agents/skills and .dsh/skills are byte-identical to .claude/skills")
    else:
        r.fail("a mirror tree is out of sync: " + "; ".join(lines))


def check_frontmatter(r: Report) -> None:
    for name in ACTIVE:
        md = ROOT / ".claude" / "skills" / name / "SKILL.md"
        if not md.is_file():
            r.fail(f"{name} has no SKILL.md")
            continue
        text = md.read_text(encoding="utf-8")
        m = re.match(r"---\r?\n(.*?)\r?\n---\r?\n", text, re.S)
        if not m:
            r.fail(f"{name} has no frontmatter")
            continue
        fm = m.group(1)
        n = re.search(r"^name:\s*(.+?)\s*$", fm, re.M)
        d = re.search(r"^description:\s*(.+?)\s*$", fm, re.M)
        ok = True
        if not n or n.group(1) != name:
            r.fail(f"{name}: frontmatter name differs from the folder")
            ok = False
        desc = d.group(1) if d else ""
        if not 20 <= len(desc) <= 1024:
            r.fail(f"{name}: description length {len(desc)} outside 20..1024")
            ok = False
        if not re.search(r"G[1-4]", desc):
            r.fail(f"{name}: description does not name its gate (G1..G4)")
            ok = False
        if ok:
            r.ok(f"{name} frontmatter ok")


def check_flow(r: Report, skip_tests: bool) -> None:
    for name in ("flow.py", "sdf_scan.py"):
        path = ROOT / name
        if not path.is_file():
            r.fail(f"{name} is missing")
            continue
        try:
            compile(path.read_text(encoding="utf-8"), str(path), "exec")
            r.ok(f"{name} compiles")
        except SyntaxError as exc:
            r.fail(f"{name} does not compile: {exc}")
    if sys.version_info < (3, 9):
        r.fail(f"Python 3.9+ is required (found {sys.version.split()[0]})")
    if skip_tests:
        return
    proc = subprocess.run([sys.executable, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider"],
                          cwd=ROOT, capture_output=True, text=True)
    if proc.returncode == 0:
        r.ok("test suite passes")
    else:
        r.fail("test suite fails: " + " ".join(proc.stdout.splitlines()[-5:] + proc.stderr.splitlines()[-3:]))


def check_documented_commands(r: Report) -> None:
    """Every flow.py command in the skills and the README must exist with its options."""
    try:
        commands = _subcommands(_load_flow())
    except Exception as exc:  # noqa: BLE001
        r.fail(f"cannot load flow.py to check documented commands: {exc}")
        return
    docs = [ROOT / ".claude" / "skills" / n / "SKILL.md" for n in ACTIVE] + [ROOT / "README.md"]
    for doc in docs:
        if not doc.is_file():
            continue
        bad: list[str] = []
        for match in COMMAND_RE.finditer(doc.read_text(encoding="utf-8")):
            sub, rest = match.group(1), match.group(2).split(" -- ")[0]
            if sub not in commands:
                bad.append(f"unknown command '{sub}'")
                continue
            for opt in re.findall(r"(?<![\w-])(--[a-z][a-z-]*)", rest):
                if opt not in commands[sub]:
                    bad.append(f"'{sub}' has no option {opt}")
        label = doc.relative_to(ROOT).as_posix()
        if bad:
            r.fail(f"{label} documents commands that do not exist: {'; '.join(sorted(set(bad)))}")
        else:
            r.ok(f"{label} documents only existing flow.py commands")


def check_constitution_and_templates(r: Report) -> None:
    con = (ROOT / "constitution.md").read_text(encoding="utf-8").lower()
    for k in CONSTITUTION_KEYWORDS:
        (r.ok if k.lower() in con else r.fail)(f"constitution {'carries' if k.lower() in con else 'lacks'} '{k}'")
    ug = (ROOT / "templates" / "USER_GUIDE.template.md").read_text(encoding="utf-8")
    count = len(re.findall(r"^## ", ug, re.M))
    (r.ok if count == 6 else r.fail)(f"USER_GUIDE.template.md has {count} sections (want 6)")
    spec = (ROOT / "templates" / "spec.template.md").read_text(encoding="utf-8")
    for h in SPEC_HEADINGS:
        found = re.search(r"^##\s+" + re.escape(h), spec, re.M)
        (r.ok if found else r.fail)(f"spec template {'has' if found else 'lacks'} '{h}'")


def check_installer_sources(r: Report) -> None:
    for name in ["flow.py", "sdf_scan.py", "constitution.md", "templates"]:
        (r.ok if (ROOT / name).exists() else r.fail)(f"installer source '{name}' {'exists' if (ROOT / name).exists() else 'is missing'}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--skip-tests", action="store_true")
    args = parser.parse_args(argv)
    r = Report()
    check_trees(r)
    check_frontmatter(r)
    check_flow(r, args.skip_tests)
    check_documented_commands(r)
    check_constitution_and_templates(r)
    check_installer_sources(r)
    print()
    if not r.fails:
        print(f"ALL {r.checks} CHECKS PASSED")
        return 0
    print(f"{len(r.fails)} of {r.checks} CHECKS FAILED")
    return 1


if __name__ == "__main__":
    sys.exit(main())
