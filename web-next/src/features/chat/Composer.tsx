import { useEffect, useRef } from "react";
import { SendIcon, StopIcon } from "../../ui/icons";
import { isSendEnter } from "./sendKey";

type Props = {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  onStop: () => void;
  streaming: boolean;
  cancelling: boolean;
  disabled?: boolean;
};

export function Composer({
  value,
  onChange,
  onSend,
  onStop,
  streaming,
  cancelling,
  disabled = false,
}: Props) {
  const areaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const area = areaRef.current;
    if (!area) return;
    area.style.height = "0px";
    area.style.height = `${Math.min(area.scrollHeight, 180)}px`;
    area.style.overflowY = area.scrollHeight > 180 ? "auto" : "hidden";
  }, [value]);

  useEffect(() => {
    if (!streaming) areaRef.current?.focus();
  }, [streaming]);

  const canSend = value.trim().length > 0 && !streaming && !disabled;

  return (
    <div className="composer-dock">
      <div className="composer-wrap">
        <div className="composer">
          <textarea
            ref={areaRef}
            rows={1}
            value={value}
            disabled={disabled}
            onChange={(event) => onChange(event.target.value)}
            onKeyDown={(event) => {
              if (
                isSendEnter({
                  key: event.key,
                  shiftKey: event.shiftKey,
                  isComposing: event.nativeEvent.isComposing,
                })
              ) {
                event.preventDefault();
                if (canSend) onSend();
              }
            }}
            placeholder="问一个人、一段情节，或者一个你拿不准的地方…"
            aria-label="输入问题"
          />
          {streaming ? (
            <button
              className="stop-button"
              onClick={onStop}
              disabled={cancelling}
              aria-label="停止这一轮"
            >
              <StopIcon width={15} height={15} />
            </button>
          ) : (
            <button
              className="send-button"
              onClick={onSend}
              disabled={!canSend}
              aria-label="发送"
            >
              <SendIcon width={17} height={17} />
            </button>
          )}
        </div>
        <div className="composer-hint">
          <span className="desktop-hint">Enter 发送 · Shift + Enter 换行</span>
          <span className="mobile-hint">轻点发送</span>
          <span>{streaming ? "正在查原文" : "基于这本书"}</span>
        </div>
      </div>
    </div>
  );
}
