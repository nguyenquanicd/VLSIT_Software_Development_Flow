"""The cross-platform tools: install.py, sync_skills.py, verify_skills.py."""
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import install  # noqa: E402
import sync_skills  # noqa: E402
import verify_skills  # noqa: E402

SKILLS = ["vlsit-sdf-specify", "vlsit-sdf-plan", "vlsit-sdf-implement", "vlsit-sdf-verify"]


def test_no_powershell_scripts_remain_in_tools():
    assert not list((ROOT / "tools").glob("*.ps1"))
    assert sorted(p.name for p in (ROOT / "tools").glob("*.py")) == [
        "install.py", "sync_skills.py", "verify_skills.py"]


def test_install_into_a_project(tmp_path, capsys):
    assert install.main(["--target", str(tmp_path)]) == 0
    for tree in (".claude", ".agents", ".dsh"):
        for skill in SKILLS:
            assert (tmp_path / tree / "skills" / skill / "SKILL.md").is_file()
    for name in ("flow.py", "sdf_scan.py", "constitution.md"):
        assert (tmp_path / ".sdf" / name).is_file()
    assert (tmp_path / ".sdf" / "templates" / "spec.template.md").is_file()
    capsys.readouterr()
    assert install.main(["--target", str(tmp_path)]) == 0
    assert "skipped (exists)" in capsys.readouterr().out


def test_installed_flow_runs_from_the_project(tmp_path):
    install.main(["--target", str(tmp_path)])
    import subprocess
    out = subprocess.run([sys.executable, str(tmp_path / ".sdf" / "flow.py"), "init"],
                         cwd=tmp_path, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert "Initialized build-new" in out.stdout  # .sdf/ and tool folders do not make it 'modify'


def test_install_force_replaces_and_flow_only_skips_skills(tmp_path):
    install.main(["--target", str(tmp_path), "--tool", "claude"])
    skill = tmp_path / ".claude" / "skills" / SKILLS[0] / "SKILL.md"
    skill.write_text("changed")
    install.main(["--target", str(tmp_path), "--tool", "claude"])
    assert skill.read_text() == "changed"
    install.main(["--target", str(tmp_path), "--tool", "claude", "--force"])
    assert skill.read_text() != "changed"
    other = tmp_path / "other"
    other.mkdir()
    install.main(["--target", str(other), "--flow-only"])
    assert (other / ".sdf" / "flow.py").is_file() and not (other / ".claude").exists()


def test_install_flow_file_that_differs_is_kept_without_force(tmp_path):
    install.main(["--target", str(tmp_path), "--skills-only"])
    assert not (tmp_path / ".sdf").exists()
    install.main(["--target", str(tmp_path), "--flow-only"])
    (tmp_path / ".sdf" / "flow.py").write_text("edited")
    install.main(["--target", str(tmp_path), "--flow-only"])
    assert (tmp_path / ".sdf" / "flow.py").read_text() == "edited"
    install.main(["--target", str(tmp_path), "--flow-only", "--force"])
    assert (tmp_path / ".sdf" / "flow.py").read_text() != "edited"


def test_install_user_goes_to_the_home_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    assert install.main(["--user", "--tool", "dsh"]) == 0
    assert (tmp_path / ".dsh" / "skills" / SKILLS[1] / "SKILL.md").is_file()
    assert not (tmp_path / ".sdf").exists()


@pytest.mark.parametrize("argv", [[], ["--user", "--target", "x"], ["--user", "--flow-only"],
                                  ["--target", "does-not-exist-xyz"]])
def test_install_argument_errors(argv):
    with pytest.raises(SystemExit) as exc:
        install.main(argv)
    assert exc.value.code == 2


def test_install_warns_about_former_skill_names(tmp_path, capsys):
    (tmp_path / ".claude" / "skills" / "sdf-old").mkdir(parents=True)
    install.main(["--target", str(tmp_path), "--tool", "claude"])
    assert "former names" in capsys.readouterr().out


def test_repo_trees_are_in_sync():
    lines = []
    assert sync_skills.sync(check=True, out=lines.append) == 0, lines
    assert sync_skills.main(["--check"]) == 0


def test_sync_detects_and_repairs_drift(tmp_path, monkeypatch):
    source = tmp_path / "src"
    shutil.copytree(ROOT / ".claude" / "skills", source)
    targets = []
    for name in ("a", "b"):
        t = tmp_path / name
        shutil.copytree(source, t)
        targets.append((name, t))
    monkeypatch.setattr(sync_skills, "SOURCE", source)
    monkeypatch.setattr(sync_skills, "TARGETS", targets)
    (targets[0][1] / SKILLS[0] / "SKILL.md").write_text("drift")
    (targets[1][1] / "stray.txt").write_text("extra")
    assert sync_skills.sync(check=True, out=lambda *_: None) == 2
    assert sync_skills.sync(out=lambda *_: None) == 1                     # repairs a, leaves the extra file
    assert (targets[1][1] / "stray.txt").exists()
    assert sync_skills.sync(check=True, out=lambda *_: None) == 1         # the extra file still counts
    assert sync_skills.sync(prune=True, out=lambda *_: None) == 1
    assert not (targets[1][1] / "stray.txt").exists()
    assert sync_skills.sync(check=True, out=lambda *_: None) == 0


def test_verify_skills_passes_on_this_repo(capsys):
    assert verify_skills.main(["--skip-tests"]) == 0
    out = capsys.readouterr().out
    assert "FAIL" not in out and "ALL" in out and "documents only existing flow.py commands" in out


def test_verify_skills_catches_a_documented_command_that_does_not_exist(tmp_path, monkeypatch):
    fake = tmp_path / "README.md"
    fake.write_text("run `python .sdf/flow.py frobnicate --now` and `python .sdf/flow.py gate --bogus`\n")
    monkeypatch.setattr(verify_skills, "ROOT", tmp_path)
    monkeypatch.setattr(verify_skills, "_load_flow", lambda: __import__("flow"))
    report = verify_skills.Report()
    verify_skills.check_documented_commands(report)
    joined = " ".join(report.fails)
    assert "frobnicate" in joined and "--bogus" in joined
