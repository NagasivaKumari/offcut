"use client";

import { useEffect, useState } from "react";
import { ApiError, verifyProposal, type VerifyRequest, type VerifyResponse } from "../api";

export type LiveVerification =
  | { status: "loading" }
  | { status: "stale"; error: string }         // 409: the design no longer compiles to the saved ID
  | { status: "error"; error: string }
  | { status: "ready"; result: VerifyResponse };

/**
 * Asks the server to verify a saved proposal again, from scratch, each time the request changes. The detail page shows
 * the stage, the layout and the cutting files from this result only, never from the saved earlier one.
 */
export function useLiveVerification(request: VerifyRequest | null): { state: LiveVerification; retry: () => void } {
  const [state, setState] = useState<LiveVerification>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  const key = request ? JSON.stringify(request) : "";
  useEffect(() => {
    if (!request) return;
    let alive = true;
    setState({ status: "loading" });
    verifyProposal(request).then(
      (result) => alive && setState({ status: "ready", result }),
      (e: unknown) => {
        if (!alive) return;
        if (e instanceof ApiError && e.status === 409) setState({ status: "stale", error: e.message });
        else setState({ status: "error", error: e instanceof ApiError ? e.message : "The proposal could not be verified." });
      },
    );
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- keyed on the request content
  }, [key, attempt]);
  return { state, retry: () => setAttempt((a) => a + 1) };
}
