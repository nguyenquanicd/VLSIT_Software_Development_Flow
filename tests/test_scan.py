import subprocess

import pytest

import sdf_scan

AWS = "AKIA" + "ABCDEFGHIJKLMNOP"          # assembled so this file is not itself a finding
GITHUB = "ghp_" + "a" * 36


def test_secret_scan_finds_known_formats_and_redacts(tmp_path):
    (tmp_path / "a.py").write_text(f'KEY = "{AWS}"\nt = "{GITHUB}"\nok = 1\n')
    result = sdf_scan.scan_secrets(tmp_path)
    rules = {f["rule"] for f in result["findings"]}
    assert {"aws-access-key-id", "github-token"} <= rules
    for f in result["findings"]:
        assert "****" in f["match"] and AWS not in f["match"] and GITHUB not in f["match"]
    assert result["scanned"] == 1


def test_secret_scan_allowlists_placeholders(tmp_path):
    (tmp_path / "a.py").write_text('password = "changeme-example-1"\napi_key = "<your-api-key-here>"\n')
    assert sdf_scan.scan_secrets(tmp_path)["findings"] == []


def test_secret_scan_flags_real_looking_assignments(tmp_path):
    (tmp_path / "a.py").write_text('api_key = "Zx81hQpL0aRt"\n')
    assert [f["rule"] for f in sdf_scan.scan_secrets(tmp_path)["findings"]] == ["secret-assignment"]


def test_secret_scan_skips_binary_large_and_excluded(tmp_path):
    (tmp_path / "bin.dat").write_bytes(b"\0\0" + AWS.encode())
    (tmp_path / "pic.png").write_text(AWS)
    (tmp_path / "big.txt").write_text(AWS + "\n" + "x" * 2_000_000)
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "dep.js").write_text(AWS)
    (tmp_path / ".sdf").mkdir()
    (tmp_path / ".sdf" / "x.py").write_text(AWS)
    result = sdf_scan.scan_secrets(tmp_path)
    assert result["findings"] == [] and result["scanned"] == 0


def test_secret_scan_reports_relative_posix_paths_and_lines(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "c.py").write_text(f"a = 1\nb = '{AWS}'\n")
    f = sdf_scan.scan_secrets(tmp_path)["findings"][0]
    assert (f["file"], f["line"]) == ("src/c.py", 2)


def test_secret_scan_missing_path(tmp_path):
    with pytest.raises(FileNotFoundError):
        sdf_scan.scan_secrets(tmp_path / "nope")


def test_audit_without_manifests_is_clean(tmp_path):
    audit = sdf_scan.audit_deps(tmp_path)
    assert audit["manifests"] == 0 and sdf_scan.deps_exit_code(audit) == 0


def test_audit_missing_tool_is_not_audited_never_pass(tmp_path, monkeypatch):
    (tmp_path / "package-lock.json").write_text("{}")
    monkeypatch.setattr(sdf_scan.shutil, "which", lambda name: None)
    audit = sdf_scan.audit_deps(tmp_path)
    assert audit["not_audited"] == 1 and audit["findings"] == 0
    assert sdf_scan.deps_exit_code(audit) == 3
    assert "NOT AUDITED" in audit["results"][0]["result"]


def _fake_run(returncode, stdout=""):
    def run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, returncode, stdout=stdout, stderr="")
    return run


@pytest.mark.parametrize("manifest,code,expected", [
    ("package-lock.json", 0, "PASS"), ("package-lock.json", 1, "FINDINGS"),
    ("requirements.txt", 1, "FINDINGS"), ("requirements-dev.txt", 0, "PASS"),
    ("go.mod", 3, "FINDINGS"), ("go.mod", 0, "PASS"),
    ("Cargo.lock", 2, "ERROR (exit 2)"),
    ("poetry.lock", 128, "NOT AUDITED (osv-scanner found no packages)"),
])
def test_audit_classifies_tool_results(tmp_path, monkeypatch, manifest, code, expected):
    (tmp_path / manifest).write_text("x")
    monkeypatch.setattr(sdf_scan.shutil, "which", lambda name: name)
    monkeypatch.setattr(sdf_scan.subprocess, "run", _fake_run(code))
    assert sdf_scan.audit_deps(tmp_path)["results"][0]["result"] == expected


def test_audit_dotnet_detects_vulnerable_packages_in_output(tmp_path, monkeypatch):
    (tmp_path / "App.csproj").write_text("<Project/>")
    monkeypatch.setattr(sdf_scan.shutil, "which", lambda name: name)
    monkeypatch.setattr(sdf_scan.subprocess, "run", _fake_run(0, "has the following vulnerable packages"))
    assert sdf_scan.audit_deps(tmp_path)["results"][0]["result"] == "FINDINGS"


def test_audit_skips_excluded_folders_and_respects_depth(tmp_path, monkeypatch):
    (tmp_path / "node_modules" / "pkg").mkdir(parents=True)
    (tmp_path / "node_modules" / "pkg" / "package-lock.json").write_text("{}")
    deep = tmp_path / "a" / "b" / "c" / "d" / "e"
    deep.mkdir(parents=True)
    (deep / "go.mod").write_text("module x")
    assert sdf_scan.audit_deps(tmp_path)["manifests"] == 0


def test_audit_timeout_is_an_error(tmp_path, monkeypatch):
    (tmp_path / "go.mod").write_text("module x")
    monkeypatch.setattr(sdf_scan.shutil, "which", lambda name: name)

    def boom(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, 1)

    monkeypatch.setattr(sdf_scan.subprocess, "run", boom)
    audit = sdf_scan.audit_deps(tmp_path, timeout_s=1)
    assert audit["errors"] == 1 and sdf_scan.deps_exit_code(audit) == 2


def test_markdown_report_lists_findings(tmp_path):
    (tmp_path / "a.py").write_text(f'k = "{AWS}"\n')
    (tmp_path / "package-lock.json").write_text("{}")
    secrets = sdf_scan.scan_secrets(tmp_path)
    audit = {"manifests": 1, "findings": 0, "errors": 0, "not_audited": 1,
             "results": [{"where": ".", "manifest": "package-lock.json", "tool": "npm",
                          "result": "NOT AUDITED (tool not installed: npm)", "output": ""}]}
    md = sdf_scan.render_markdown(secrets, audit)
    assert "a.py:1" in md and "NOT AUDITED" in md and "FINDINGS" in md


def test_cli_exit_codes(tmp_path, capsys):
    (tmp_path / "ok.py").write_text("x = 1\n")
    assert sdf_scan._main(["secrets", "--path", str(tmp_path)]) == 0
    (tmp_path / "bad.py").write_text(f'k = "{AWS}"\n')
    assert sdf_scan._main(["secrets", "--path", str(tmp_path), "--json"]) == 1
    assert sdf_scan._main(["secrets", "--path", str(tmp_path / "missing")]) == 2
    assert sdf_scan._main(["deps", "--path", str(tmp_path)]) == 0
