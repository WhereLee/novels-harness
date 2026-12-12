"""Sync and async knowledge eval runs share one report structure (D-93)."""

from __future__ import annotations

import time
from pathlib import Path

from bookfriend.evaluation import EvalRunner
from bookfriend.harness.jobs import JobRegistry
from bookfriend.harness.knowledge import KnowledgeJobs
from bookfriend.harness.knowledge.probe import ProbeAnswer
from bookfriend.knowledge import KnowledgeStore, PriorVersion, ProbeCase
from bookfriend.library import BookRecord


class FakeAgent:
    def run_question(self, question: str) -> ProbeAnswer:
        return ProbeAnswer(
            question=question,
            answer="一灯用一阳指。",
            status="ok",
            elapsed_ms=1,
            usage={
                "prompt_tokens": 1,
                "completion_tokens": 1,
                "reasoning_tokens": 0,
                "cached_tokens": 0,
                "cache_miss_tokens": 1,
                "llm_calls": 1,
                "tool_calls": 1,
                "web_calls": 0,
            },
            tool_trace=[
                {
                    "tool": "read_chapter",
                    "args": {"chapter": 1, "start": 1, "end": 2},
                    "observation": {"text": "一灯用一阳指。"},
                }
            ],
        )


def prepare(tmp_path: Path) -> BookRecord:
    record = BookRecord(id="book-1", title="测试书").bind(
        tmp_path / "book-1"
    )
    record.root.mkdir(parents=True)
    knowledge = KnowledgeStore(record.knowledge_root)
    knowledge.priors.create(
        PriorVersion(
            id="p1",
            book_id="book-1",
            content="这是一本武侠小说。",
        )
    )
    knowledge.priors.promote("p1")
    knowledge.probes.create(
        ProbeCase(
            id="probe-1",
            book_id="book-1",
            question="一灯用什么功夫？",
            expect={"must_include": ["一阳指"], "min_citations": 1},
        )
    )
    return record


def by_id(payload: dict) -> dict:
    registry = JobRegistry(max_concurrent_per_owner=2)
    detach = registry.attach_controller()
    jobs = KnowledgeJobs(registry)
    try:
        job_id = jobs.submit(
            kind="eval",
            book_id="book-1",
            label="评测",
            work=lambda: payload,
        )
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            current = jobs.poll("book-1", job_id)
            if current["status"] != "running":
                return current
            time.sleep(0.01)
        raise AssertionError("job did not settle")
    finally:
        detach()
        registry.dispose_all()


def test_sync_and_async_eval_reports_share_structure(tmp_path: Path) -> None:
    record = prepare(tmp_path)
    runner = EvalRunner(record, lambda prior, prior_id: FakeAgent())

    report = runner.run()
    sync_payload = report.to_dict()

    async_job = by_id(sync_payload)

    assert async_job["status"] == "succeeded"
    assert async_job["result"] == sync_payload
    assert set(async_job["result"]) == set(sync_payload)
    assert report.status in {"passed", "insufficient"}
