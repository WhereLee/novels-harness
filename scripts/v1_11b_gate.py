#!/usr/bin/env python3
"""V1-11b S12 gate: run pytest/ruff/evidence audit and bind artifacts.

Reproducible: ``python scripts/v1_11b_gate.py``. Writes
``docs/harness-v1/V1-11b-gate.json`` with provenance captured before the
artifact write, so a clean tree yields ``dirty=false``/``dirtyCode=false``.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from evidence_provenance import provenance  # noqa: E402

STAGE = "V1-11b"
OUT = ROOT / "docs" / "harness-v1" / f"{STAGE}-gate.json"
DOCS = ROOT / "docs" / "harness-v1"

SUMMARY = re.compile(
    r"(?:(?P<passed>\d+) passed)?(?:, )?(?:(?P<failed>\d+) failed)?"
    r"(?:, )?(?:(?P<skipped>\d+) skipped)?(?:, )?(?:(?P<errors>\d+) errors?)?"
    r"(?:, )?(?:(?P<xfailed>\d+) xfailed)?(?: in [\d.]+s)"
)
AUDIT = re.compile(
    r"checked=(\d+) missing_path=(\d+) bad_range=(\d+) snippet_miss=(\d+)"
)


def env() -> dict:
    return {**os.environ, "NO_COLOR": "1", "FORCE_COLOR": "0"}


def run_pytest() -> dict:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rs", "--no-header",
         "-p", "no:cacheprovider", "-p", "no:color"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
        errors="replace", env=env(),
    )
    clean = re.sub(r"\x1b\[[0-9;]*m", "", proc.stdout)
    tail = clean.strip().splitlines()[-1] if clean.strip() else ""
    counts = {"passed": 0, "failed": 0, "skipped": 0, "errors": 0,
              "xfailed": 0}
    match = SUMMARY.search(tail)
    if match:
        for key, value in match.groupdict().items():
            if value:
                counts[key] = int(value)
    ok = (
        proc.returncode == 0
        and counts["failed"] == 0
        and counts["errors"] == 0
        and counts["xfailed"] == 0
        and counts["passed"] > 0
    )
    return {
        "status": "passed" if ok else "failed",
        **counts,
        "exitCode": proc.returncode,
        "summary": tail,
        **({"stdoutTail": proc.stdout[-4000:]} if not ok else {}),
    }


def run_ruff() -> dict:
    proc = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "src", "tests"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
        errors="replace", env=env(),
    )
    return {
        "status": "passed" if proc.returncode == 0 else "failed",
        "exitCode": proc.returncode,
        **({"stdoutTail": proc.stdout[-2000:] + proc.stderr[-2000:]}
           if proc.returncode != 0 else {}),
    }


def run_audit() -> dict:
    proc = subprocess.run(
        [sys.executable, "scripts/audit_evidence.py"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
        errors="replace", env=env(),
    )
    match = AUDIT.search(proc.stdout)
    checked = missing = bad_range = snippet_miss = -1
    if match:
        checked, missing, bad_range, snippet_miss = map(
            int, match.groups()
        )
    ok = (
        proc.returncode == 0
        and checked >= 0
        and missing == 0
        and bad_range == 0
        and snippet_miss == 0
    )
    return {
        "status": "passed" if ok else "failed",
        "checked": checked,
        "missing": missing,
        "badRange": bad_range,
        "snippetMiss": snippet_miss,
        "exitCode": proc.returncode,
    }


def check_artifact(name: str, *, require_clean: bool = True) -> dict:
    path = DOCS / name
    entry: dict = {"file": name, "exists": path.exists()}
    if not path.exists():
        entry["status"] = "failed"
        return entry
    payload = json.loads(path.read_text(encoding="utf-8"))
    prov = payload.get("provenance", {}) or {}
    status = str(payload.get("status") or "")
    ok = status == "passed"
    if require_clean and prov.get("dirtyCode") is not False:
        ok = False
    if name.endswith("conformance.json"):
        totals = payload.get("totals") or {}
        entry["totals"] = totals
        if not totals or totals.get("failed"):
            ok = False
    entry.update(
        status="passed" if ok else "failed",
        artifactStatus=status,
        commit=prov.get("commit", ""),
        dirtyCode=prov.get("dirtyCode"),
    )
    return entry


def check_ledger() -> dict:
    path = DOCS / f"{STAGE}-review-ledger.json"
    if not path.exists():
        return {"file": path.name, "status": "failed", "reason": "missing"}
    rounds = json.loads(path.read_text(encoding="utf-8"))
    findings = [item for entry in rounds for item in entry["findings"]]
    open_items = [
        item["id"] for item in findings
        if not str(item.get("fix_commit") or "").strip()
    ]
    zero_rounds = [
        f"{entry['round']}:{entry['lane']}"
        for entry in rounds
        if entry.get("verdict") == "zero_blocking"
    ]
    ok = len(rounds) >= 3 and bool(zero_rounds) and not open_items
    return {
        "file": path.name,
        "status": "passed" if ok else "failed",
        "rounds": len(rounds),
        "zeroBlocking": zero_rounds,
        "openFindings": open_items,
    }


def main() -> int:
    started = time.perf_counter()

    if subprocess.run(
        ["git", "status", "--porcelain", "--", "src", "scripts", "tests",
         "web-next/src", "pyproject.toml"],
        cwd=ROOT, capture_output=True, text=True,
    ).stdout.strip():
        print("warning: code paths dirty; provenance will show it",
              file=sys.stderr)

    pytest_result = run_pytest()
    print(f"pytest: {pytest_result['status']}", flush=True)
    ruff_result = run_ruff()
    print(f"ruff: {ruff_result['status']}", flush=True)
    audit_result = run_audit()
    print(f"audit: {audit_result['status']}", flush=True)
    artifacts = {
        "conformance": check_artifact(f"{STAGE}-conformance.json"),
        "recovery": check_artifact("V1-11a-recovery.json"),
        "e2e": check_artifact("V1-11a-e2e.json"),
        "perf": check_artifact("V1-11a-perf.json"),
    }
    ledger = check_ledger()
    for name, entry in artifacts.items():
        print(f"{name}: {entry['status']}", flush=True)
    print(f"ledger: {ledger['status']}", flush=True)

    checks = {
        "pytest": pytest_result,
        "ruff": ruff_result,
        "evidenceAudit": audit_result,
        **artifacts,
        "review": ledger,
    }
    ok = all(
        entry["status"] == "passed"
        for entry in checks.values()
    )
    artifact = {
        "stage": STAGE,
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "provenance": provenance(),
        "status": "passed" if ok else "failed",
        "checks": checks,
        "elapsedMs": int((time.perf_counter() - started) * 1000),
    }
    OUT.write_text(
        json.dumps(artifact, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"artifact: {OUT.relative_to(ROOT)} status={artifact['status']}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
