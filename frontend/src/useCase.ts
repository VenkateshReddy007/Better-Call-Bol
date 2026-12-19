import { useCallback, useEffect, useRef, useState } from "react";
import { request } from "./api";
import type { Case } from "./api";

export function useCase() {
  const [data, setData] = useState<Case>();
  const [connection, setConnection] = useState<"loading" | "connected" | "offline">("loading");
  const issued = useRef(0);
  const applied = useRef(0);
  const revision = useRef(-1);
  const refresh = useCallback(async (signal?: AbortSignal) => {
    const sequence = ++issued.current;
    try {
      const result = await request<Case>("/api/case", undefined, signal);
      if (!signal?.aborted && sequence > applied.current && result.revision >= revision.current) {
        applied.current = sequence;
        revision.current = result.revision;
        setData(result);
        setConnection("connected");
      }
      return result;
    } catch {
      if (!signal?.aborted && sequence > applied.current) {
        applied.current = sequence;
        setConnection("offline");
      }
      return undefined;
    }
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    let timeout: number;
    let delay = 1000;
    async function poll() {
      delay = await refresh(controller.signal) ? 1000 : Math.min(delay * 2, 8000);
      if (!controller.signal.aborted) timeout = window.setTimeout(poll, delay);
    }
    void poll();
    return () => {
      controller.abort();
      window.clearTimeout(timeout);
    };
  }, [refresh]);
  return { data, connection, refresh };
}
