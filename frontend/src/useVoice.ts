import { BolnaWebCall } from "@bolna/web-call";
import type { CallError, Session } from "@bolna/web-call";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, request } from "./api";
import type { Role } from "./api";

type VoiceState = "idle" | "minting" | "permission" | "connecting" | "active" | "ended" | "error";

const messages: Record<CallError["code"], string> = {
  mint_failed: "Bolna could not start this call. Check the setup and retry.",
  at_capacity: "The Bolna account is at its call limit. End another call and retry.",
  microphone_denied: "Microphone access was blocked. Allow it in your browser and retry.",
  connect_failed: "The call was disconnected. You can retry or continue with manual input.",
  call_rejected: "Bolna declined the call. Check the agent and retry.",
  autoplay_blocked: "Audio playback was blocked. Start the call again using the Speak button.",
  already_active: "End the current call before starting another.",
};

function close(correlation?: string) {
  if (!correlation) return;
  void fetch("/api/bolna/end", {
    method: "POST", keepalive: true, headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ correlation }),
  }).catch(() => undefined);
}

export function useVoice(onChange: () => void) {
  const callRef = useRef<BolnaWebCall | null>(null);
  const correlationRef = useRef<string>(undefined);
  const [voice, setVoice] = useState<{ state: VoiceState; role?: Role; message?: string }>({ state: "idle" });

  const stop = useCallback((showEnded = true) => {
    const current = callRef.current;
    callRef.current = null;
    if (!current) return;
    void current.stop().catch(() => undefined);
    close(correlationRef.current);
    correlationRef.current = undefined;
    if (showEnded) setVoice({ state: "ended" });
  }, []);

  useEffect(() => {
    function unload() { stop(false); }
    window.addEventListener("pagehide", unload);
    return () => {
      window.removeEventListener("pagehide", unload);
      stop(false);
    };
  }, [stop]);

  function start(role: Role, language: "en" | "hi") {
    stop(false);
    setVoice({ state: "minting", role });
    let mintMessage: string | undefined;
    const call = new BolnaWebCall({
      getSession: async () => {
        try {
          const result = await request<{ correlation: string; session: Session }>(`/api/bolna/session/${role}`, { language });
          if (callRef.current !== call) {
            close(result.correlation);
            throw new Error("Call ended");
          }
          correlationRef.current = result.correlation;
          setVoice({ state: "permission", role });
          return result.session;
        } catch (error) {
          if (error instanceof ApiError) mintMessage = error.message;
          throw error;
        }
      },
    });
    callRef.current = call;
    call.on("media-permission", () => {
      if (callRef.current === call) setVoice({ state: "connecting", role });
    });
    call.on("call-start", () => {
      if (callRef.current === call) setVoice({ state: "active", role });
      onChange();
    });
    call.on("error", (error) => {
      if (callRef.current !== call) return;
      setVoice({ state: "error", role, message: mintMessage ?? messages[error.code] });
      stop(false);
      onChange();
    });
    call.on("call-end", ({ reason }) => {
      if (callRef.current !== call) return;
      stop(false);
      setVoice({ state: "ended", role, message: reason === "failed" ? messages.connect_failed : "Call ended. Case facts are saved." });
      onChange();
    });
    void call.start().catch(() => {
      if (callRef.current !== call) return;
      stop(false);
      setVoice({ state: "error", role, message: mintMessage ?? messages.connect_failed });
    });
  }
  return { voice, start, stop };
}
