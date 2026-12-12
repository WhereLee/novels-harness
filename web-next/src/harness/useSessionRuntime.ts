import { useCallback, useEffect, useMemo, useSyncExternalStore } from "react";
import { SessionRuntime } from "./runtime";
import type { ProjectionState } from "./store";

export type SessionRuntimeHandle = {
  runtime: SessionRuntime;
  state: ProjectionState;
  submit: (text: string) => Promise<void>;
  cancelTurn: () => Promise<string | null>;
};

export function useSessionRuntime(sessionId: string): SessionRuntimeHandle {
  const runtime = useMemo(() => new SessionRuntime(sessionId), [sessionId]);
  const subscribe = useCallback(
    (listener: () => void) => runtime.store.subscribe(listener),
    [runtime],
  );
  const getSnapshot = useCallback(() => runtime.store.getState(), [runtime]);
  const state = useSyncExternalStore(subscribe, getSnapshot, getSnapshot);

  useEffect(() => {
    runtime.connect();
    return () => runtime.dispose();
  }, [runtime]);

  const submit = useCallback(
    (text: string) => runtime.submit(text),
    [runtime],
  );
  const cancelTurn = useCallback(
    () => runtime.cancelTurn(),
    [runtime],
  );

  return { runtime, state, submit, cancelTurn };
}
