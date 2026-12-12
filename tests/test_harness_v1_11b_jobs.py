"""V1-11b: knowledge jobs ride the harness JobRegistry (D-65 closure)."""

from __future__ import annotations

import time

import pytest

from bookfriend.harness.jobs import JobError, JobRegistry
from bookfriend.harness.knowledge import KnowledgeJobError, KnowledgeJobs


def make_jobs(owner_limit: int = 2) -> tuple[JobRegistry, KnowledgeJobs, object]:
    registry = JobRegistry(max_concurrent_per_owner=owner_limit)
    detach = registry.attach_controller()
    return registry, KnowledgeJobs(registry), detach


def wait_settled(
    jobs: KnowledgeJobs,
    book_id: str,
    job_id: str,
    timeout: float = 5.0,
) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        payload = jobs.poll(book_id, job_id)
        if payload["status"] != "running":
            return payload
        time.sleep(0.01)
    raise AssertionError(f"job {job_id} did not settle")


def test_submit_requires_attached_controller() -> None:
    registry = JobRegistry()
    jobs = KnowledgeJobs(registry)
    with pytest.raises(JobError) as caught:
        jobs.submit(
            kind="evaluation",
            book_id="book-1",
            label="评测",
            work=lambda: {},
        )
    assert caught.value.code == "JOB_CONTROLLER_UNAVAILABLE"
    registry.dispose_all()


def test_completed_job_maps_to_legacy_payload() -> None:
    registry, jobs, detach = make_jobs()
    try:
        job_id = jobs.submit(
            kind="evaluation",
            book_id="book-1",
            label="评测",
            work=lambda: {"passed": 3, "total": 4},
        )
        payload = wait_settled(jobs, "book-1", job_id)
        assert payload["status"] == "succeeded"
        assert payload["job_id"] == job_id
        assert payload["book_id"] == "book-1"
        assert payload["kind"] == "evaluation"
        assert payload["result"] == {"passed": 3, "total": 4}
        assert payload["error"] == ""
        assert payload["created_at"]
        assert payload["finished_at"]

        view = registry.get(job_id)
        assert view.scope == {"bookId": "book-1"}
        raw = registry.result(job_id)
        assert raw == '{"passed": 3, "total": 4}'
        assert registry.result(job_id) == raw

        with pytest.raises(KeyError):
            jobs.poll("book-2", job_id)
    finally:
        detach()
        registry.dispose_all()


def test_knowledge_job_error_detail_is_user_facing() -> None:
    registry, jobs, detach = make_jobs()

    def boom() -> dict:
        raise KnowledgeJobError("原文文本缺失，无法评测")

    try:
        job_id = jobs.submit(
            kind="evaluation",
            book_id="book-1",
            label="评测",
            work=boom,
        )
        payload = wait_settled(jobs, "book-1", job_id)
        assert payload["status"] == "failed"
        assert payload["result"] is None
        assert payload["error"] == "原文文本缺失，无法评测"
    finally:
        detach()
        registry.dispose_all()


def test_unexpected_error_detail_is_typed_and_truncated() -> None:
    registry, jobs, detach = make_jobs()

    def crash() -> dict:
        raise RuntimeError("x" * 400)

    try:
        job_id = jobs.submit(
            kind="selection",
            book_id="book-1",
            label="先验选择",
            work=crash,
        )
        payload = wait_settled(jobs, "book-1", job_id)
        assert payload["status"] == "failed"
        assert payload["error"].startswith("RuntimeError: ")
        assert len(payload["error"]) == 300
    finally:
        detach()
        registry.dispose_all()


def test_job_limit_keeps_legacy_detail_path() -> None:
    registry, jobs, detach = make_jobs(owner_limit=1)
    gate = time.monotonic() + 2.0
    try:
        first = jobs.submit(
            kind="evaluation",
            book_id="book-1",
            label="评测一",
            work=lambda: _sleep_until(gate),
        )
        with pytest.raises(JobError) as caught:
            jobs.submit(
                kind="evaluation",
                book_id="book-1",
                label="评测二",
                work=lambda: {},
            )
        assert caught.value.code == "JOB_LIMIT_REACHED"
        payload = wait_settled(jobs, "book-1", first)
        assert payload["status"] == "succeeded"
    finally:
        detach()
        registry.dispose_all()


def _sleep_until(deadline: float) -> dict:
    while time.monotonic() < deadline:
        time.sleep(0.01)
    return {"ok": True}
