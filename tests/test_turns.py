from __future__ import annotations

import threading
import time

from bookfriend.turns import TurnRuntime


def test_turn_runtime_replays_after_cursor() -> None:
    runtime = TurnRuntime("turn-1", "session-1", "q")
    assert runtime.publish("status", {"message": "在翻书"}) == 1
    assert runtime.publish("delta", {"text": "a"}) == 2
    assert runtime.publish("delta", {"text": "b"}) == 3

    assert [event.seq for event in runtime.events_after(0)] == [1, 2, 3]
    assert [event.seq for event in runtime.events_after(1)] == [2, 3]
    assert runtime.events_after(3) == []
    assert runtime.closed is False


def test_turn_runtime_terminal_is_idempotent() -> None:
    runtime = TurnRuntime("turn-2", "session-1", "q")
    runtime.publish("delta", {"text": "a"})
    assert runtime.publish("done", {"answer": "a"}) == 2
    assert runtime.closed is True
    assert runtime.status == "done"
    assert runtime.done_event.is_set()
    terminal = runtime.terminal_event
    assert terminal is not None
    assert terminal.seq == 2
    assert terminal.kind == "done"

    # Late events from a worker must not reopen or append to a finished turn.
    assert runtime.publish("delta", {"text": "late"}) == 2
    assert [event.kind for event in runtime.events_after(0)] == [
        "delta",
        "done",
    ]


def test_turn_runtime_waiter_wakes_on_publish() -> None:
    runtime = TurnRuntime("turn-3", "session-1", "q")
    seen: list[int] = []

    def waiter() -> None:
        events = runtime.wait_after(0, timeout=1.0)
        seen.extend(event.seq for event in events)

    thread = threading.Thread(target=waiter)
    thread.start()
    time.sleep(0.05)
    runtime.publish("status", {"message": "在翻书"})
    thread.join(timeout=1.0)

    assert seen == [1]
