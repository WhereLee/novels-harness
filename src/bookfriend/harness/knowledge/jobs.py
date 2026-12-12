"""Book-scoped knowledge jobs on the harness JobRegistry (D-65 closure)."""

from __future__ import annotations

import json
import threading
from concurrent.futures import Future
from datetime import datetime, timezone
from typing import Any, Callable

from bookfriend.harness.jobs import JobOutcome, JobRegistry, JobRun, JobSpec


class KnowledgeJobError(Exception):
    """Producer failure whose message is the user-facing detail (HTTP ?)."""


def _iso(ms: int | None) -> str:
    if ms is None:
        return ""
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat()


class KnowledgeJobs:
    """Thin book-scoped adapter over unowned registry jobs.

    Job state, settlement and concurrency live in ``JobRegistry``; this class
    only maps the registry view to the legacy ``/knowledge/jobs`` payload
    consumed by the pre-existing knowledge panel.
    """

    def __init__(self, registry: JobRegistry) -> None:
        self.registry = registry

    def submit(
        self,
        *,
        kind: str,
        book_id: str,
        label: str,
        work: Callable[[], dict[str, Any]],
    ) -> str:
        done: Future = Future()

        def producer(_handle: Any) -> JobRun:
            def run() -> None:
                try:
                    result = work()
                    done.set_result(
                        JobOutcome(
                            status="completed",
                            result=json.dumps(result, ensure_ascii=False),
                        )
                    )
                except Exception as error:  # noqa: BLE001 - job failure payload
                    detail = (
                        str(error)
                        if isinstance(error, KnowledgeJobError)
                        else f"{type(error).__name__}: {error}"
                    )
                    done.set_result(
                        JobOutcome(status="failed", detail=detail[:300])
                    )

            thread = threading.Thread(
                target=run, name=f"knowledge-{kind}", daemon=True
            )
            thread.start()
            return JobRun(done=done, cancel=lambda _reason: None)

        spec = JobSpec(
            kind=kind,
            label=label,
            scope={"bookId": book_id},
            run=producer,
        )
        return self.registry.start(spec)

    def poll(self, book_id: str, job_id: str) -> dict[str, Any]:
        view = self.registry.get(job_id)
        scope = view.scope or {}
        if scope.get("bookId") != book_id:
            raise KeyError(job_id)
        status = {
            "completed": "succeeded",
            "failed": "failed",
            "killed": "failed",
        }.get(view.status, "running")
        result: dict[str, Any] | None = None
        if view.status == "completed":
            raw = self.registry.result(job_id)
            if raw:
                try:
                    parsed = json.loads(raw)
                except ValueError:
                    parsed = None
                if isinstance(parsed, dict):
                    result = parsed
        error = view.detail if view.status in {"failed", "killed"} else ""
        return {
            "job_id": view.id,
            "book_id": book_id,
            "kind": view.kind,
            "status": status,
            "result": result,
            "error": error or "",
            "created_at": _iso(view.started_at),
            "finished_at": _iso(view.finished_at),
        }


__all__ = ["KnowledgeJobError", "KnowledgeJobs"]
