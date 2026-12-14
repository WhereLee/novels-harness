"""Shared containment and logging for observer callbacks and listeners.

A failing listener must never disrupt the primary operation (append, cancel,
delivery, send), but it must not vanish silently either. These helpers keep
the "callback failure does not break the main flow" semantics while recording
every contained failure with its traceback under one predictable format.
"""

from __future__ import annotations

import logging
from typing import Any, Callable

log = logging.getLogger("bookfriend.harness.callbacks")


def note_failure(
    label: str,
    error: BaseException | None = None,
    *,
    logger: logging.Logger | None = None,
) -> None:
    """Log one contained callback/listener failure; never raises."""

    exc_info: Any = (
        True
        if error is None
        else (type(error), error, error.__traceback__)
    )
    (logger or log).warning("%s failed; continuing", label, exc_info=exc_info)


def run_callback(
    callback: Callable[..., Any],
    *args: Any,
    label: str,
    logger: logging.Logger | None = None,
    **kwargs: Any,
) -> bool:
    """Invoke one callback; contain and log any ``Exception``.

    Returns ``True`` when the callback returned normally, ``False`` when it
    raised. Only ``Exception`` is contained so ``KeyboardInterrupt`` and
    ``SystemExit`` still propagate as before.
    """

    try:
        callback(*args, **kwargs)
    except Exception as error:
        note_failure(label, error, logger=logger)
        return False
    return True


__all__ = ["note_failure", "run_callback"]
