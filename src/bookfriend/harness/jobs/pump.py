"""Registry-owned pull pump: copies job output sources into the ring."""

from __future__ import annotations

import logging
import math
import threading
import time
from dataclasses import dataclass
from typing import Callable, Sequence

from .types import JobOutputSource

# A zero or negative poll interval would spin the pump thread at full speed.
_MIN_POLL_MS = 5.0
# Transient source failures are retried with a bounded exponential backoff.
_RETRY_BASE_S = 0.05
_RETRY_MAX_S = 1.0
_RETRY_MAX_EXPONENT = 10


@dataclass
class _SourceState:
    source: JobOutputSource
    cursor: int = 0
    failures: int = 0
    retry_at: float = 0.0


class Pump:
    """Drain every source in array order at a bounded cadence.

    ``is_closed`` reports that the job settled; the pump then drains once more
    and exits, so the ring holds every copied byte before retention trims it.
    A source that raises is logged and retried with backoff, so a transient
    read failure neither freezes the job nor silently drops later output.
    """

    def __init__(
        self,
        sources: Sequence[JobOutputSource],
        *,
        poll_ms: float,
        is_closed: Callable[[], bool],
        append: Callable[[str, "str | None", bool], None],
        spill: Callable[[int, "str | None"], None],
        logger: logging.Logger | None = None,
    ) -> None:
        self._states = [_SourceState(source=source) for source in sources]
        try:
            poll = float(poll_ms)
        except (TypeError, ValueError):
            poll = _MIN_POLL_MS
        if not math.isfinite(poll):
            poll = _MIN_POLL_MS
        self._poll_s = max(poll, _MIN_POLL_MS) / 1000.0
        self._is_closed = is_closed
        self._append = append
        self._spill = spill
        self._logger = logger or logging.getLogger(__name__)
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._run, name="harness-jobs-pump", daemon=True
        )

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def join(self) -> None:
        if self._thread.is_alive() and self._thread is not threading.current_thread():
            self._thread.join()

    def _drain(self) -> None:
        now = time.monotonic()
        for index, state in enumerate(self._states):
            if state.retry_at > now:
                continue
            try:
                read = state.source.read(state.cursor)
            except Exception as error:
                state.failures += 1
                delay = min(
                    _RETRY_MAX_S,
                    _RETRY_BASE_S
                    * (2 ** min(state.failures - 1, _RETRY_MAX_EXPONENT)),
                )
                state.retry_at = now + delay
                self._logger.warning(
                    "jobs: output source read failed (attempt %d); retrying "
                    "in %.3fs: %s",
                    state.failures,
                    delay,
                    error,
                )
                continue
            state.failures = 0
            state.retry_at = 0.0
            state.cursor = read.next_offset
            self._spill(index, read.spill_path)
            if read.text == "":
                continue
            self._append(read.text, state.source.channel, read.lossy)

    def _run(self) -> None:
        while not self._stop.is_set() and not self._is_closed():
            self._drain()
            self._stop.wait(self._poll_s)
        self._drain()


__all__ = ["Pump"]
