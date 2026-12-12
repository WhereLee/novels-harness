#!/usr/bin/env python3
"""V1-11a C13: aggregate the C01-C13 conformance matrix into one artifact.

Every seed either runs its test files (pytest), runs web vitest (C08), or
verifies the already-produced stage artifacts (C12/C13). Counts must add up:
collected == passed + failed + skipped, skips only live-LLM gates.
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

DEFAULT_STAGE = "V1-11a"

PYTEST_SEEDS = [
    ("C01", ["tests/test_harness_v1_01_*.py"]),
    ("C02", ["tests/test_harness_v1_02a_*.py"]),
    ("C03", ["tests/test_harness_v1_02b_*.py"]),
    ("C04", ["tests/test_harness_v1_03_*.py"]),
    ("C05", ["tests/test_harness_v1_04_*.py"]),
    ("C06", ["tests/test_harness_v1_05_*.py"]),
    ("C07", [
        "tests/test_harness_v1_06_*.py",
        "tests/test_api_mux.py",
        "tests/test_api_client_stream.py",
        "tests/test_api_reconnect.py",
        "tests/test_api_fastapi.py",
        "tests/test_api_contract.py",
        "tests/test_api_controller.py",
    ]),
    ("C09", ["tests/test_harness_v1_08a_*.py", "tests/test_harness_v1_08b_*.py"]),
    ("C10", ["tests/test_harness_v1_09a_*.py", "tests/test_harness_v1_09b_*.py"]),
    ("C11", ["tests/test_harness_v1_10a_*.py"]),
    ("C12", ["tests/test_app_v1_10b_*.py"]),
    ("C13", [
        "tests/test_harness_v1_11a_*.py",
        "tests/test_harness_v1_11b_*.py",
    ]),
]

ARTIFACT_CHECKS = {
    "C12": [
        "V1-10b-parity.json",
        "V1-10b-conformance.json",
        "V1-10b-mutations.json",
        "V1-10b-rollback.json",
        "V1-10b-evidence-scan.json",
    ],
    "C13": [
        "V1-11a-e2e.json",
        "V1-11a-recovery.json",
        "V1-11a-perf.json",
        "V1-11a-browser.json",
        "V1-11a-ui-gate.json",
        "V1-11a-trace.jsonl",
    ],
}

SUMMARY = re.compile(
    r"(?:(?P<passed>\d+) passed)?(?:, )?(?:(?P<failed>\d+) failed)?"
    r"(?:, )?(?:(?P<skipped>\d+) skipped)?(?:, )?(?:(?P<errors>\d+) errors?)?"
    r"(?:, )?(?:(?P<xfailed>\d+) xfailed)?(?: in [\d.]+s)"
)
COLLECTED = re.compile(r"collected (\d+) items")


def resolve(patterns: list[str]) -> list[str]:
    files: list[str] = []
    for pattern in patterns:
        base = ROOT / Path(pattern).parent
        for path in sorted(base.glob(Path(pattern).name)):
            files.append(str(path.relative_to(ROOT)))
    return files


def run_pytest(seed: str, patterns: list[str]) -> dict:
    files = resolve(patterns)
    if not files:
        return {"seed": seed, "kind": "pytest", "files": [], "status": "missing"}
    started = time.perf_counter()
    env = {**os.environ, "NO_COLOR": "1", "FORCE_COLOR": "0"}
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rs", "--no-header",
         "-p", "no:cacheprovider", "-p", "no:color", *files],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    elapsed = int((time.perf_counter() - started) * 1000)
    clean = re.sub(r"\x1b\[[0-9;]*m", "", proc.stdout)
    tail = clean.strip().splitlines()[-1] if clean.strip() else ""
    skip_reasons = [
        line.split(":", 1)[1].strip()
        for line in clean.splitlines()
        if line.startswith("SKIPPED [") and ":" in line
    ]
    counts = {"passed": 0, "failed": 0, "skipped": 0, "errors": 0, "xfailed": 0}
    match = SUMMARY.search(tail)
    if match:
        for key, value in match.groupdict().items():
            if value:
                counts[key] = int(value)
    collected_match = COLLECTED.search(proc.stdout)
    collected = int(collected_match.group(1)) if collected_match else (
        counts["passed"] + counts["failed"] + counts["skipped"] + counts["errors"]
    )
    accounted = counts["passed"] + counts["failed"] + counts["skipped"] + counts["errors"]
    live_only_skips = all(
        "RUN_LIVE_LLM" in reason for reason in skip_reasons
    )
    ok = (
        proc.returncode == 0
        and counts["failed"] == 0
        and counts["errors"] == 0
        and counts["xfailed"] == 0
        and collected > 0
        and collected == accounted
        and live_only_skips
    )
    return {
        "seed": seed,
        "kind": "pytest",
        "files": files,
        "collected": collected,
        "passed": counts["passed"],
        "failed": counts["failed"],
        "skipped": counts["skipped"],
        "errors": counts["errors"],
        "exitCode": proc.returncode,
        "elapsedMs": elapsed,
        "summary": tail,
        "skipReasons": skip_reasons,
        "status": "passed" if ok else "failed",
        **({"stdoutTail": proc.stdout[-4000:]} if not ok else {}),
    }


def run_vitest() -> dict:
    started = time.perf_counter()
    env = {**os.environ, "NO_COLOR": "1", "FORCE_COLOR": "0"}
    proc = subprocess.run(
        "npx vitest run --reporter=dot",
        cwd=ROOT / "web-next",
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=True,
        env=env,
    )
    elapsed = int((time.perf_counter() - started) * 1000)
    clean = re.sub(r"\x1b\[[0-9;]*m", "", proc.stdout)
    tests = files = 0
    for line in clean.splitlines():
        m = re.search(r"Tests\s+(\d+) failed \| (\d+) passed", line)
        if m:
            tests = int(m.group(2))
        m = re.search(r"Tests\s+(\d+) passed", line)
        if m and not tests:
            tests = int(m.group(1))
        f = re.search(r"Test Files\s+(\d+) passed", line)
        if f:
            files = int(f.group(1))
    ok = proc.returncode == 0 and tests > 0
    return {
        "seed": "C08",
        "kind": "vitest",
        "files": sorted(
            str(p.relative_to(ROOT)) for p in (ROOT / "web-next/src").rglob("*.test.ts")
        ),
        "tests": tests,
        "testFiles": files,
        "exitCode": proc.returncode,
        "elapsedMs": elapsed,
        "summary": (proc.stdout.strip().splitlines() or [""])[-1],
        "status": "passed" if ok else "failed",
        **({"stdoutTail": proc.stdout[-4000:] + proc.stderr[-2000:]} if not ok else {}),
    }


def check_artifacts(seed: str, names: list[str]) -> dict:
    entries = []
    ok = True
    for name in names:
        path = ROOT / "docs" / "harness-v1" / name
        entry: dict = {"file": name, "exists": path.exists()}
        if path.suffix == ".jsonl":
            size = path.stat().st_size if path.exists() else 0
            entry["bytes"] = size
            entry["status"] = "passed" if size > 0 else "failed"
            if size <= 0:
                ok = False
            entries.append(entry)
            continue
        if path.exists():
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                payload = {}
            status = str(payload.get("status") or "")
            if not status and {"total", "passed", "failed"} <= set(payload):
                total = int(payload.get("total") or 0)
                passed_count = int(payload.get("passed") or 0)
                failed_count = int(payload.get("failed") or 0)
                status = (
                    "passed"
                    if total > 0 and failed_count == 0 and passed_count == total
                    else "failed"
                )
            entry["status"] = status or "unknown"
            provenance = payload.get("provenance", {}) or {}
            entry["commit"] = provenance.get("commit", "")
            entry["dirtyCode"] = provenance.get("dirtyCode")
            if status != "passed" or provenance.get("dirtyCode") is not False:
                ok = False
        else:
            ok = False
        entries.append(entry)
    return {"seed": seed, "kind": "artifact", "artifacts": entries,
            "status": "passed" if ok else "failed"}


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", default=DEFAULT_STAGE)
    stage = parser.parse_args().stage
    out = ROOT / "docs" / "harness-v1" / f"{stage}-conformance.json"
    seeds: list[dict] = []
    for seed, patterns in PYTEST_SEEDS:
        result = run_pytest(seed, patterns)
        seeds.append(result)
        if result["status"] == "passed" and seed in ARTIFACT_CHECKS:
            seeds.append(check_artifacts(seed, ARTIFACT_CHECKS[seed]))
            result = seeds[-1]
        print(f"{seed}: {result['status']}", flush=True)

    seeds.append(run_vitest())
    print(f"C08: {seeds[-1]['status']}", flush=True)
    if not any(
        item["kind"] == "artifact" and item["seed"] == "C13" for item in seeds
    ):
        seeds.append(check_artifacts("C13", ARTIFACT_CHECKS["C13"]))
    print(f"C13: {seeds[-1]['status']}", flush=True)

    failed = [s for s in seeds if s["status"] != "passed"]
    artifact = {
        "stage": stage,
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "provenance": provenance(),
        "status": "passed" if not failed else "failed",
        "seeds": seeds,
        "totals": {
            "seeds": len(seeds),
            "passed": len(seeds) - len(failed),
            "failed": len(failed),
        },
    }
    out.write_text(json.dumps(artifact, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"artifact: {out.relative_to(ROOT)} status={artifact['status']}")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
