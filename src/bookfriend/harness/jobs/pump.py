"""Registry-owned pull pump: copies job output sources into the ring."""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from typing import Callable, Sequence

from .types import JobOutputSource


@dataclass
class _SourceState:
    source: JobOutputSource
    cursor: int = 0
    failed: bool = False


class Pump:
    """Drain every source in array order at a bounded cadence.

    ``is_closed`` reports that the job settled; the pump then drains once more
    and exits, so the ring holds every copied byte before retention trims it.
    A source that raises is contained: it reads as exhausted from then on, so
    the job settles instead of freezing on a pump failure.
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
        self._poll_s = poll_ms / 1000.0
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
        for index, state in enumerate(self._states):
            if state.failed:
                continue
            try:
                read = state.source.read(state.cursor)
            except Exception as error:
                state.failed = True
                self._logger.warning(
                    "jobs: output source stopped after failure: %s", error
                )
                continue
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
