"use client";

import { useEffect, useState } from "react";
import { ApiError, getStockGroups, type MaterialPayload, type StockClasses } from "../api";

export type StockClassesState =
  | { status: "idle" }
  | { status: "loading"; key: string }
  | { status: "error"; key: string; error: string }
  | { status: "ready"; key: string; data: StockClasses };

/** Identifies a material set, so a revision is only ever used with the materials it was read for. */
export const materialsKey = (m: MaterialPayload[] | null): string => (m ? JSON.stringify(m) : "");

/**
 * The server's stock classes (labels G1, G2, ... and their inventory revision) for a material set. Refetched whenever the
 * materials change or `reload` is called, for example after the server answered INVENTORY_STALE.
 */
export function useStockClasses(materials: MaterialPayload[] | null): { state: StockClassesState; reload: () => void } {
  const [state, setState] = useState<StockClassesState>({ status: "idle" });
  const [attempt, setAttempt] = useState(0);
  const key = materialsKey(materials);
  useEffect(() => {
    if (!materials || materials.length === 0) {
      setState({ status: "idle" });
      return;
    }
    let alive = true;
    setState({ status: "loading", key });
    getStockGroups(materials).then(
      (data) => alive && setState({ status: "ready", key, data }),
      (e: unknown) => alive && setState({ status: "error", key, error: e instanceof ApiError ? e.message : "The stock classes could not be read." }),
    );
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- keyed on the material content
  }, [key, attempt]);
  return { state, reload: () => setAttempt((a) => a + 1) };
}

/** The revision to send with a check: only from a ready answer for exactly these materials, otherwise none. */
export function revisionFor(state: StockClassesState, materials: MaterialPayload[]): string | null {
  return state.status === "ready" && state.key === materialsKey(materials) ? state.data.inventory_revision : null;
}
