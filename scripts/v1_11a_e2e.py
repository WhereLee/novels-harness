#!/usr/bin/env python3
"""V1-11a E2E evidence: build, run the 17 Playwright tests, record the result.

Uses the JSON reporter written to a temporary file plus the standard list
output. The gate requires 17/17 passed, 0 skipped, 0 failed. Traces stay
``retain-on-failure`` per playwright.config.ts, so a green run records none.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from evidence_provenance import provenance  # noqa: E402

OUT = ROOT / "docs" / "harness-v1" / "V1-11a-e2e.json"
EXPECTED_TESTS = 17


def collect_specs(suites: list[dict], file_hint: str = "") -> list[dict]:
    specs: list[dict] = []
    for suite in suites:
        file = suite.get("file") or file_hint
        for spec in suite.get("specs") or []:
            tests = spec.get("tests") or []
            statuses = [test.get("status") for test in tests]
            specs.append(
                {
                    "file": file,
                    "title": spec.get("title", ""),
                    "ok": bool(spec.get("ok")),
                    "statuses": statuses,
                    "durationMs": sum(
                        int(result.get("duration") or 0)
                        for test in tests
                        for result in (test.get("results") or [])
                    ),
                }
            )
        specs.extend(collect_specs(suite.get("suites") or [], file))
    return specs


def main() -> int:
    started = time.perf_counter()
    build = subprocess.run(
        "npm run build",
        cwd=ROOT / "web-next",
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=True,
    )
    build_ok = build.returncode == 0
    print(f"build: {'passed' if build_ok else 'failed'}", flush=True)

    report_path = Path(tempfile.mkstemp(prefix="v111a-playwright-", suffix=".json")[1])
    env = {**os.environ, "PLAYWRIGHT_JSON_OUTPUT_NAME": str(report_path)}
    run = subprocess.run(
        "npx playwright test --reporter=list,json",
        cwd=ROOT / "web-next",
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=True,
        env=env,
        timeout=900,
    )
    elapsed = int((time.perf_counter() - started) * 1000)
    report: dict = {}
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        report = {}
    finally:
        try:
            report_path.unlink(missing_ok=True)
        except OSError:
            pass  # Windows: reporter child may still hold the handle briefly

    specs = collect_specs(report.get("suites") or [])
    passed = sum(1 for spec in specs if all(status == "expected" for status in spec["statuses"]))
    failed = sum(
        1
        for spec in specs
        if any(status in {"unexpected", "flaky"} for status in spec["statuses"])
    )
    skipped = sum(
        1 for spec in specs if any(status == "skipped" for status in spec["statuses"])
    )
    status_ok = (
        build_ok
        and run.returncode == 0
        and len(specs) == EXPECTED_TESTS
        and passed == EXPECTED_TESTS
        and failed == 0
        and skipped == 0
    )
    stdout_tail = (run.stdout or "").strip().splitlines()[-5:]
    artifact = {
        "stage": "V1-11a",
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "provenance": provenance(),
        "status": "passed" if status_ok else "failed",
        "expectedTests": EXPECTED_TESTS,
        "counts": {
            "total": len(specs),
            "passed": passed,
            "failed": failed,
            "skipped": skipped,
        },
        "build": {"exitCode": build.returncode},
        "playwright": {
            "exitCode": run.returncode,
            "elapsedMs": elapsed,
            "stdoutTail": stdout_tail,
            **(
                {"stderrTail": (run.stderr or "")[-3000:]}
                if run.returncode != 0
                else {}
            ),
        },
        "trace": "retain-on-failure",
        "specs": specs,
    }
    if not status_ok:
        artifact["buildTail"] = (build.stdout or "")[-2000:] + (build.stderr or "")[-2000:]
        artifact["playwright"]["stdoutFull"] = (run.stdout or "")[-6000:]
        artifact["playwright"]["stderrFull"] = (run.stderr or "")[-6000:]
    OUT.write_text(json.dumps(artifact, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        f"e2e: {artifact['status']} total={len(specs)} passed={passed} "
        f"failed={failed} skipped={skipped}",
        flush=True,
    )
    print(f"artifact: {OUT.relative_to(ROOT)} status={artifact['status']}")
    return 0 if status_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
