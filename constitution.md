# Constitution — SDD flow

Invariant rules applied to every step of the flow.

1. **Spec is the single source of truth.** Code must trace back to the spec.
2. **Evidence, not claims.** Every number is measured, or written `NOT MEASURED`.
3. **Safe by design.** The LLM never handles private keys, never spends money,
   never publishes, and never edits `flow.py` or gate logic.
4. **Write only your task output.** The LLM writes only the current task's
   output file; it never writes `state.json`, gate reports, or `flow.py`.
5. **No commit before approval.** No commit/push without a human approval signature.
6. **Change-control.** Changes after approval reopen the lowest affected step.
7. **Modify — never rebuild from scratch.** New features are additive; existing
   behavior and UI are unchanged unless listed and approved.
8. **Decision taxonomy.** D1 (business) — the user decides, asked plainly with a
   recommended default. D2 (technical) — the tool decides + explains + logs, the
   user only approves. D3 (trivial) — the tool decides + logs. Never force a
   jargon choice on the user.
