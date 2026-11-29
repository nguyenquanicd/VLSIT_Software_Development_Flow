# Changelog

## 2.0.0

Cross-platform, enforced flow. Breaking: the flow now installs into `.sdf/` of the
project and the commands are `python .sdf/flow.py ...`.

### Added
- `tools/install.py`, `tools/sync_skills.py`, `tools/verify_skills.py` replace the PowerShell
  scripts: they run on Windows, Linux and macOS with the Python standard library only.
- `sdf_scan.py`: secret scan and dependency audit (ported from the legacy PowerShell scripts)
  and the `security-scan` command; the Verify gate fails on findings or on audits that did not run.
- `run-tests` command: runs the test command without a shell and records exit code, duration
  and peak memory into `test-report.md`; the Implement gate fails until the tests pass.
- `waive`, `decide`, `reopen` commands (waivers, D1/D2/D3 decision log, change control).
- Requirement traceability check: every `REQ-...` id needs a task and a traceability row.
- Required headings and non-empty content are checked at every draft gate.
- Baseline snapshot at `init` (modify track) for VCS-independent minimal-change checking.
- `pyproject.toml` (pytest `pythonpath`), CI workflow on three operating systems.

### Changed
- `--project` defaults to the current directory.
- `init` refuses to overwrite an existing flow without `--force` (the old state is backed up).
- `approve` runs the gate first and refuses on any FAIL; it needs a human terminal or an
  explicit `--non-interactive`, which is recorded in the gate report.
- `gate` and the other commands return exit codes (0 success, 1 check failed, 2 usage or state error).
- Mode detection is language independent (any project file besides docs, licence and VCS meta files).
- UI-file detection uses extensions, folder names and name tokens instead of the substring "ui".
- `run-task` validates the step, the task name and the order.
- Skills: commands use `.sdf/flow.py`; Plan records the approved scope; Verify adds `review` and
  `security-scan`.

### Removed
- PowerShell tools (`tools/*.ps1`) and the duplicate `legacy/agents` copy.
