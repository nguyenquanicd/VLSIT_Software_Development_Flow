"""Security scans used by the Verify step: secret scan and dependency audit.

Cross-platform (Windows, Linux, macOS), Python standard library only.
Ported from the former PowerShell scripts scan-secrets.ps1 and audit-deps.ps1.

  python sdf_scan.py secrets --path <dir> [--json]
  python sdf_scan.py deps    --path <dir>

Exit codes:
  secrets: 0 clean, 1 findings, 2 error
  deps:    0 all PASS (or no manifests), 1 findings, 2 audit error, 3 some NOT AUDITED

The LLM must never edit this file (see constitution.md).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

DEFAULT_EXCLUDE_DIRS = frozenset({
    ".git", "node_modules", "vendor", "bin", "obj", "dist", "build", ".gradle",
    "Pods", ".venv", "venv", "__pycache__", "target", ".idea", ".vs", ".sdf",
})

BINARY_EXTENSIONS = frozenset({
    ".exe", ".dll", ".so", ".dylib", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".bmp",
    ".webp", ".pdf", ".zip", ".gz", ".tar", ".7z", ".jar", ".aar", ".apk", ".aab",
    ".ipa", ".db", ".sqlite", ".woff", ".woff2", ".ttf", ".otf", ".mp3", ".mp4",
    ".mov", ".class", ".pyc", ".o", ".a", ".lib", ".pdb", ".docx", ".xlsx", ".pptx",
})

SECRET_RULES: list[tuple[str, str]] = [
    ("aws-access-key-id", r"\b(AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("private-key-block", r"-----BEGIN (RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY( BLOCK)?-----"),
    ("github-token", r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"),
    ("github-fine-grained-token", r"\bgithub_pat_[A-Za-z0-9_]{50,}\b"),
    ("slack-token", r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"),
    ("google-api-key", r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    ("stripe-live-key", r"\b[sr]k_live_[0-9A-Za-z]{20,}\b"),
    ("anthropic-api-key", r"\bsk-ant-[A-Za-z0-9_\-]{20,}\b"),
    ("openai-style-key", r"\bsk-(proj-)?[A-Za-z0-9_\-]{32,}\b"),
    ("jwt", r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"),
    ("azure-storage-key", r"AccountKey=[A-Za-z0-9+/=]{40,}"),
    ("url-with-credentials", r"://[^/\s:@'\"]+:[^/\s:@'\"]{4,}@[^/\s'\"]+"),
    ("connection-string-password", r"(?i)\b(password|pwd)\s*=\s*[^;\s'\"]{6,}"),
    ("secret-assignment",
     r"(?i)\b(api[_-]?key|secret|token|passwd|password|pwd|client[_-]?secret|access[_-]?key|private[_-]?key)"
     r"\b['\"]?\s*[:=]\s*['\"][^'\"\s]{8,}['\"]"),
]
_ALLOWLISTED_RULES = {"secret-assignment", "connection-string-password", "url-with-credentials"}
_ALLOW = re.compile(
    r"(?i)example|changeme|change-me|placeholder|your[_-]|<[^>]+>|\{\{|\$\{|xxxx|\*\*\*"
    r"|dummy|sample|redacted|not[_-]?a[_-]?secret|fake"
)
_COMPILED = [(name, re.compile(pattern)) for name, pattern in SECRET_RULES]


def _walk(root: Path, exclude: frozenset[str], max_depth: int | None = None):
    """Yield files under root, pruning excluded directories (never descends into them)."""
    root = root.resolve()
    for dirpath, dirnames, filenames in os.walk(root):
        depth = len(Path(dirpath).relative_to(root).parts)
        if max_depth is not None and depth >= max_depth:
            dirnames[:] = []
        else:
            dirnames[:] = [d for d in sorted(dirnames) if d not in exclude]
        for name in sorted(filenames):
            yield Path(dirpath) / name


def scan_secrets(root: Path | str, exclude: frozenset[str] = DEFAULT_EXCLUDE_DIRS,
                 max_file_kb: int = 1024) -> dict:
    """Scan the working tree for well-known secret formats.

    Matches are redacted: the first four characters and the length only. A clean result
    is evidence, not proof: it covers the working tree only and the formats listed here.
    """
    root = Path(root)
    if not root.exists():
        raise FileNotFoundError(f"path not found: {root}")
    base = root.resolve()
    files = [base] if base.is_file() else _walk(base, exclude)
    findings: list[dict] = []
    scanned = skipped = 0
    for path in files:
        try:
            size = path.stat().st_size
            if path.suffix.lower() in BINARY_EXTENSIONS or size > max_file_kb * 1024:
                skipped += 1
                continue
            with open(path, "rb") as handle:
                if b"\0" in handle.read(4096):
                    skipped += 1
                    continue
            scanned += 1
            rel = path.name if base.is_file() else path.relative_to(base).as_posix()
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                for number, line in enumerate(handle, start=1):
                    line = line.rstrip("\r\n")
                    if len(line) > 2000:
                        continue
                    for name, rx in _COMPILED:
                        match = rx.search(line)
                        if not match:
                            continue
                        value = match.group(0)
                        if name in _ALLOWLISTED_RULES and _ALLOW.search(value):
                            continue
                        redacted = f"{value[:4]}****({len(value)} chars)"
                        findings.append({"file": rel, "line": number, "rule": name, "match": redacted})
                        break
        except OSError:
            skipped += 1
    return {"scanned": scanned, "skipped": skipped, "findings": findings}


# --------------------------------------------------------------------------
# Dependency audit
# --------------------------------------------------------------------------

_OSV_NAMES = frozenset({
    "pnpm-lock.yaml", "yarn.lock", "poetry.lock", "Pipfile.lock", "pubspec.lock",
    "Podfile.lock", "Package.resolved", "composer.lock", "Gemfile.lock",
    "gradle.lockfile", "pom.xml", "build.gradle", "build.gradle.kts",
})


def _audit_job(path: Path) -> dict | None:
    name = path.name
    if name == "go.mod":
        return {"tool": "govulncheck", "args": ["./..."], "kind": "go"}
    if name == "package-lock.json":
        return {"tool": "npm", "args": ["audit", "--audit-level=high"], "kind": "npm"}
    if re.fullmatch(r"requirements.*\.txt", name):
        return {"tool": "pip-audit", "args": ["-r", name], "kind": "pip"}
    if name == "Cargo.lock":
        return {"tool": "cargo", "args": ["audit"], "kind": "cargo"}
    if path.suffix in (".csproj", ".sln"):
        return {"tool": "dotnet", "args": ["list", name, "package", "--vulnerable", "--include-transitive"],
                "kind": "dotnet"}
    if name in _OSV_NAMES:
        return {"tool": "osv-scanner", "args": ["scan", "source", "-r", "."], "kind": "osv"}
    return None


def _classify(kind: str, code: int, output: str) -> str:
    if kind == "go":
        return "PASS" if code == 0 else "FINDINGS" if code == 3 else f"ERROR (exit {code})"
    if kind == "dotnet":
        if "has the following vulnerable packages" in output:
            return "FINDINGS"
        return "PASS" if code == 0 else f"ERROR (exit {code})"
    if kind == "osv":
        if code == 0:
            return "PASS"
        if code == 1:
            return "FINDINGS"
        if code == 128:
            return "NOT AUDITED (osv-scanner found no packages)"
        return f"ERROR (exit {code})"
    return "PASS" if code == 0 else "FINDINGS" if code == 1 else f"ERROR (exit {code})"


def audit_deps(root: Path | str, exclude: frozenset[str] = DEFAULT_EXCLUDE_DIRS,
               max_depth: int = 4, timeout_s: int = 600) -> dict:
    """Run the native vulnerability audit of every dependency manifest under root.

    A missing tool is NOT AUDITED, never PASS: a skipped audit does not satisfy the gate.
    """
    base = Path(root).resolve()
    if not base.exists():
        raise FileNotFoundError(f"path not found: {root}")
    jobs: list[dict] = []
    seen: set[tuple] = set()
    for path in _walk(base, exclude, max_depth=max_depth):
        job = _audit_job(path)
        if not job:
            continue
        key = (str(path.parent), job["kind"], path.name if job["kind"] in ("pip", "dotnet") else "")
        if key in seen:
            continue
        seen.add(key)
        job.update(dir=path.parent, manifest=path.name)
        jobs.append(job)

    results: list[dict] = []
    for job in jobs:
        rel = job["dir"].relative_to(base).as_posix()
        where = "." if rel in ("", ".") else rel
        exe = shutil.which(job["tool"])
        if not exe:
            results.append({"where": where, "manifest": job["manifest"], "tool": job["tool"],
                            "result": f"NOT AUDITED (tool not installed: {job['tool']})", "output": ""})
            continue
        try:
            proc = subprocess.run([exe, *job["args"]], cwd=job["dir"], capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", timeout=timeout_s)
            output = (proc.stdout + proc.stderr).strip()
            result = _classify(job["kind"], proc.returncode, output)
        except subprocess.TimeoutExpired:
            output, result = "", f"ERROR (timeout after {timeout_s}s)"
        except OSError as exc:
            output, result = str(exc), "ERROR (cannot start tool)"
        results.append({"where": where, "manifest": job["manifest"], "tool": job["tool"],
                        "result": result, "output": output})

    return {
        "manifests": len(jobs),
        "results": results,
        "findings": sum(1 for r in results if r["result"] == "FINDINGS"),
        "errors": sum(1 for r in results if r["result"].startswith("ERROR")),
        "not_audited": sum(1 for r in results if r["result"].startswith("NOT AUDITED")),
    }


def deps_exit_code(audit: dict) -> int:
    if audit["findings"]:
        return 1
    if audit["errors"]:
        return 2
    if audit["not_audited"]:
        return 3
    return 0


def render_markdown(secrets: dict, audit: dict) -> str:
    """Render docs/sdf/security-scan.md from the two scan results."""
    lines = ["# Security scan", "", "## Secret scan", ""]
    lines.append(f"- scanned files: {secrets['scanned']}, skipped: {secrets['skipped']}")
    lines.append(f"- findings: {len(secrets['findings'])}")
    for f in secrets["findings"]:
        lines.append(f"  - {f['file']}:{f['line']} [{f['rule']}] {f['match']}")
    lines += ["", "## Dependency audit", ""]
    lines.append(f"- manifests found: {audit['manifests']}")
    lines.append(f"- findings: {audit['findings']}, errors: {audit['errors']}, "
                 f"not audited: {audit['not_audited']}")
    for r in audit["results"]:
        lines.append(f"  - {r['where']}/{r['manifest']} ({r['tool']}): {r['result']}")
    lines += ["", "## Result", ""]
    if secrets["findings"]:
        lines.append("- FINDINGS in the secret scan: treat every real secret as leaked "
                     "(rotate it, remove it from history).")
    if audit["findings"]:
        lines.append("- FINDINGS in the dependency audit: fix or waive each one.")
    if audit["errors"] or audit["not_audited"]:
        lines.append("- Some audits did not run: a skipped audit is not a pass; "
                     "install the tool or waive the item with a reason.")
    if not (secrets["findings"] or audit["findings"] or audit["errors"] or audit["not_audited"]):
        lines.append("- clean for the formats and tools covered; this is evidence, not proof.")
    return "\n".join(lines) + "\n"


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sdf_scan", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sp = sub.add_parser("secrets", help="scan the working tree for secrets")
    sp.add_argument("--path", default=".")
    sp.add_argument("--json", action="store_true")
    sp = sub.add_parser("deps", help="audit dependency manifests")
    sp.add_argument("--path", default=".")
    args = parser.parse_args(argv)
    try:
        if args.command == "secrets":
            result = scan_secrets(args.path)
            if args.json:
                print(json.dumps(result))
            else:
                for f in result["findings"]:
                    print(f"{f['file']}:{f['line']} [{f['rule']}] {f['match']}")
                print(f"Scanned {result['scanned']} file(s), skipped {result['skipped']}. "
                      f"Findings: {len(result['findings'])}.")
            return 1 if result["findings"] else 0
        audit = audit_deps(args.path)
        for r in audit["results"]:
            print(f"{r['where']}/{r['manifest']} ({r['tool']}): {r['result']}")
        for r in audit["results"]:
            if r["result"] == "FINDINGS" or r["result"].startswith("ERROR"):
                print(f"--- {r['tool']} in {r['where']}: first lines of the raw output")
                print("\n".join(r["output"].splitlines()[:15]))
        print(f"Manifests: {audit['manifests']}; findings {audit['findings']}, "
              f"errors {audit['errors']}, not audited {audit['not_audited']}.")
        return deps_exit_code(audit)
    except FileNotFoundError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(_main())
