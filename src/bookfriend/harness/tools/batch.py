"""Ordered, barrier-aware tool batch execution."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Sequence

from ..llm.cancel import CancelToken
from ..llm.types import ToolCallBlock
from .pipeline import PreparedToolCall, ToolPipeline
from .types import ToolResult


@dataclass(frozen=True)
class ToolBatchResult:
    results: tuple[ToolResult, ...]
    aborted: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "results", tuple(self.results))


def execute_tool_batch(
    calls: Sequence[ToolCallBlock],
    pipeline: ToolPipeline,
    *,
    cancel: CancelToken | None = None,
    max_parallel: int = 10,
) -> ToolBatchResult:
    if type(max_parallel) is not int or max_parallel <= 0:
        raise ValueError("max_parallel must be a positive integer")
    results: list[ToolResult] = []
    aborted = False
    index = 0
    pending: PreparedToolCall | ToolResult | None = None
    while index < len(calls):
        if cancel is not None and cancel.cancelled:
            for call in calls[index:]:
                results.append(pipeline.abort_before_dispatch(call))
            aborted = True
            break
        if pending is not None:
            first = pending
            pending = None
        else:
            try:
                first = pipeline.prepare(calls[index], cancel)
            except Exception as error:
                results.append(pipeline.internal_failure(calls[index], error))
                index += 1
                continue
        if isinstance(first, ToolResult):
            results.append(first)
            index += 1
            continue
        if pipeline.execution_mode(first) == "exclusive":
            try:
                results.append(pipeline.dispatch(first, cancel))
            except Exception as error:
                results.append(
                    pipeline.internal_failure(first.execution.call, error)
                )
            index += 1
            continue

        slots: list[PreparedToolCall | ToolResult] = [first]
        next_index = index + 1
        while next_index < len(calls) and len(slots) < max_parallel:
            try:
                candidate = pipeline.prepare(calls[next_index], cancel)
            except Exception as error:
                slots.append(
                    pipeline.internal_failure(calls[next_index], error)
                )
                next_index += 1
                continue
            if isinstance(candidate, ToolResult):
                slots.append(candidate)
                next_index += 1
                continue
            if pipeline.execution_mode(candidate) != "parallel":
                pending = candidate
                break
            slots.append(candidate)
            next_index += 1

        dispatched = [
            (position, slot)
            for position, slot in enumerate(slots)
            if isinstance(slot, PreparedToolCall)
        ]
        settled: dict[int, ToolResult] = {}
        if dispatched:
            with ThreadPoolExecutor(
                max_workers=len(dispatched),
                thread_name_prefix="harness-tool-batch",
            ) as executor:
                futures = {
                    position: executor.submit(pipeline.dispatch, slot, cancel)
                    for position, slot in dispatched
                }
                for position, future in futures.items():
                    try:
                        settled[position] = future.result()
                    except Exception as error:
                        slot = slots[position]
                        assert isinstance(slot, PreparedToolCall)
                        settled[position] = pipeline.internal_failure(
                            slot.execution.call,
                            error,
                        )
        for position, slot in enumerate(slots):
            results.append(slot if isinstance(slot, ToolResult) else settled[position])
        index = next_index

    aborted = aborted or (cancel is not None and cancel.cancelled)
    return ToolBatchResult(tuple(results), aborted=aborted)


__all__ = ["ToolBatchResult", "execute_tool_batch"]
