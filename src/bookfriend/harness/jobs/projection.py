"""Durable job catalog projection: the roster one session's log carries."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..projection.registry import ProjectionRegistry
from ..session.types import SessionEvent, SessionHeader


def _row(event: SessionEvent) -> dict[str, Any]:
    data = event.data
    return {
        "jobId": str(data.get("jobId")),
        "kind": str(data.get("kind")),
        "label": str(data.get("label") or ""),
        "startedAt": int(data.get("startedAt") or 0),
        "status": "running",
        "finishedAt": None,
        "cause": None,
        "detail": None,
        "producerReported": None,
    }


@dataclass(frozen=True)
class JobCatalogProjection:
    """Jobs registered in one session log, first settlement wins."""

    key: str = "jobCatalog"
    state_version: int = 1

    def init(self, header: SessionHeader, inherited_event_count: int) -> dict[str, Any]:
        return {"inherited": inherited_event_count, "jobs": []}

    def apply(self, state: dict[str, Any], event: SessionEvent) -> dict[str, Any]:
        if event.seq < state["inherited"]:
            return state
        if event.type == "job/registered":
            job_id = event.data.get("jobId")
            if any(row["jobId"] == job_id for row in state["jobs"]):
                return state
            jobs = [*state["jobs"], _row(event)]
            return {"inherited": state["inherited"], "jobs": jobs}
        if event.type == "job/settled":
            job_id = event.data.get("jobId")
            jobs = []
            changed = False
            for row in state["jobs"]:
                if row["jobId"] != job_id or row["status"] != "running":
                    jobs.append(row)
                    continue
                jobs.append(
                    {
                        **row,
                        "status": str(event.data.get("status")),
                        "finishedAt": int(
                            event.data.get("finishedAt") or event.time
                        ),
                        "cause": event.data.get("cause"),
                        "detail": event.data.get("detail"),
                        "producerReported": event.data.get("producerReported"),
                    }
                )
                changed = True
            if not changed:
                return state
            return {"inherited": state["inherited"], "jobs": jobs}
        return state

    def view(self, state: dict[str, Any]) -> dict[str, Any]:
        return {"jobs": [dict(row) for row in state["jobs"]]}


def jobs_registry() -> ProjectionRegistry:
    """Default projections plus the two subagent keys and the job catalog."""

    from ..subagent.projection import subagent_registry

    registry = subagent_registry()
    registry.register(JobCatalogProjection())
    return registry


__all__ = ["JobCatalogProjection", "jobs_registry"]
