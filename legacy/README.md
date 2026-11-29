# Legacy: the nine-skill flow

The previous version of the flow (requirements, options, design, plan, build, review, release,
feedback and the `flow` coordinator) is kept here for reference only.

- It is **not** installed by `tools/install.py` and is **not** checked by `tools/verify_skills.py`.
- Its helper scripts are Windows PowerShell and are archived as they were. The two scripts that the
  current flow still needs were ported to cross-platform Python in `sdf_scan.py`
  (`scan-secrets.ps1` → secret scan, `audit-deps.ps1` → dependency audit), and
  `measure-memory.ps1` is replaced by `flow.py run-tests`.
- Release and feedback steps live only here; see the main README, section Scope.
- The older Codex copy (`legacy/agents`) was byte-identical to `legacy/claude` and was removed;
  it remains available in the git history.
