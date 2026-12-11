"""Compaction triggers and manual maintenance entry point."""

from __future__ import annotations

from typing import Callable

from ..llm.cancel import CancelToken
from ..meter.meter import TokenMeter
from ..session.session import Session
from .pruner import PruneConfig, prune_session
from .region import (
    RangeChangedError,
    SelectedRange,
    compact_region,
    inspect_open_turn,
    select_range,
    unmatched_compaction_start,
    validate_region,
)
from .types import (
    CompactSpec,
    CompactionError,
    CompactionResult,
    ManualCompactionError,
    SummaryInput,
    SummaryOutput,
)

MODEL_SWITCH_COMPACTION_FAILED = "MODEL_SWITCH_COMPACTION_FAILED"


class BasicCompactionEngine:
    def __init__(
        self,
        *,
        ask_model: Callable[[SummaryInput], SummaryOutput],
        meter: TokenMeter,
        spec: CompactSpec,
        prune_config: PruneConfig = PruneConfig(),
        provider: str | None = None,
        model: str | None = None,
    ) -> None:
        self.ask_model = ask_model
        self.meter = meter
        self.spec = spec
        self.prune_config = prune_config
        self.provider = provider
        self.model = model

    def _summarize(self, range_: SelectedRange, session: Session) -> SummaryOutput:
        provider, model = self._route(session)
        input_ = SummaryInput(
            messages=tuple(
                entry.message
                for entry in range_.entries
                if isinstance(entry.message, dict)
            ),
            provider=provider,
            model=model,
            max_tokens=self.spec.summary_max_tokens,
        )
        return self.ask_model(input_)

    def _route(self, session: Session) -> tuple[str | None, str | None]:
        if self.provider and self.model:
            return self.provider, self.model
        for event in reversed(session.events):
            if event.type == "request/header":
                header = event.data.get("header")
                if isinstance(header, dict):
                    return (
                        header.get("provider") or self.provider,
                        header.get("model") or self.model,
                    )
            if event.type == "assistant/message":
                source = event.data.get("message", {}).get("source")
                if isinstance(source, dict):
                    return (
                        source.get("provider") or self.provider,
                        source.get("model") or self.model,
                    )
        return self.provider, self.model

    def _compact(
        self,
        session: Session,
        *,
        owner: int | None,
        retain_tokens: int,
        require_below_threshold: bool,
        trigger: str,
        header: dict | None = None,
    ) -> CompactionResult | None:
        measurement = self.meter.measure(session, header=header)
        prune_session(session, self.prune_config)
        measurement = self.meter.measure(session, header=header)
        if measurement.total < self.spec.threshold and trigger == "pre-step":
            return None
        range_ = select_range(
            session, measurement.nodes, retain_tokens=retain_tokens
        )
        if range_ is None:
            if require_below_threshold:
                raise CompactionError(
                    "context pressure exceeds the threshold but no compactable "
                    "range is available",
                    code=MODEL_SWITCH_COMPACTION_FAILED,
                )
            return None
        return compact_region(
            session,
            range_,
            lambda input_: self._summarize(range_, session),
            owner=owner,
            stability="whole-surface",
        )

    def compact_if_needed(
        self,
        session: Session,
        *,
        trigger: str = "pre-step",
        owner: int | None = None,
        header: dict | None = None,
        require_below_threshold: bool = False,
        signal: CancelToken | None = None,
    ) -> CompactionResult | None:
        if signal is not None:
            signal.raise_if_cancelled()
        if trigger == "pre-step":
            measurement = self.meter.measure(session, header=header)
            if measurement.total < self.spec.threshold:
                return None
        elif trigger == "context-overflow":
            prune_session(session, self.prune_config)
        else:
            raise ValueError(f"unsupported compaction trigger: {trigger!r}")
        result: CompactionResult | None = None
        for _attempt in range(max(1, self.spec.compaction_retries)):
            try:
                result = self._compact(
                    session,
                    owner=owner,
                    retain_tokens=(
                        0 if trigger == "context-overflow" else self.spec.retain
                    ),
                    require_below_threshold=require_below_threshold,
                    trigger=trigger,
                    header=header,
                )
            except ManualCompactionError as error:
                if error.code == "busy":
                    return None
                raise
            if result is None:
                return None
            after = self.meter.measure(session)
            if after.total < self.spec.threshold:
                return result
            if trigger == "context-overflow":
                return result
        if require_below_threshold:
            raise CompactionError(
                "context pressure remains above threshold after compaction",
                code=MODEL_SWITCH_COMPACTION_FAILED,
            )
        return result

    def compact_now(
        self,
        session: Session,
        *,
        signal: CancelToken | None = None,
    ) -> CompactionResult | None:
        if signal is not None:
            signal.raise_if_cancelled()
        if inspect_open_turn(session) is not None:
            raise ManualCompactionError(
                "manual compaction requires an idle agent", code="busy"
            )
        if unmatched_compaction_start(session) is not None:
            raise ManualCompactionError("another compaction is running", code="busy")
        measurement = self.meter.measure(session)
        range_ = select_range(
            session, measurement.nodes, retain_tokens=self.spec.retain
        )
        if range_ is None:
            return None
        try:
            validate_region(session, range_.start_seq, range_.end_seq)
            return compact_region(
                session,
                range_,
                lambda input_: self._summarize(range_, session),
                owner=None,
                stability="selected-span",
                flush=session.flush,
            )
        except ManualCompactionError:
            raise
        except RangeChangedError as error:
            raise ManualCompactionError(str(error), code="changed") from error
        except CompactionError as error:
            code = error.code if error.code in ManualCompactionError.CODES else "summary"
            raise ManualCompactionError(str(error), code=code) from error


__all__ = ["BasicCompactionEngine", "MODEL_SWITCH_COMPACTION_FAILED"]
