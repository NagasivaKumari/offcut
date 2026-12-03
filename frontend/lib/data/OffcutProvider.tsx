"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { openOffcutStore, StorageError, type OffcutStore } from "@/lib/storage";

type StoreState =
  | { status: "loading" }
  | { status: "error"; error: string }
  | { status: "ready"; store: OffcutStore };

interface Ctx {
  state: StoreState;
  /** Increments after every write in this tab or another tab. */
  version: number;
  /** Call after a successful write so every view reloads its data. */
  changed: () => void;
}

const OffcutContext = createContext<Ctx | null>(null);
const CHANNEL = "offcut-data";

export function OffcutProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<StoreState>({ status: "loading" });
  const [version, setVersion] = useState(0);
  const [channel, setChannel] = useState<BroadcastChannel | null>(null);

  useEffect(() => {
    let alive = true;
    openOffcutStore().then(
      (store) => alive && setState({ status: "ready", store }),
      (e: unknown) => alive && setState({
        status: "error",
        error: e instanceof StorageError ? e.message : "Browser storage could not be opened.",
      }),
    );
    if (typeof BroadcastChannel !== "undefined") {
      const ch = new BroadcastChannel(CHANNEL);
      ch.onmessage = () => setVersion((v) => v + 1);
      setChannel(ch);
      return () => {
        alive = false;
        ch.close();
      };
    }
    return () => {
      alive = false;
    };
  }, []);

  const changed = useCallback(() => {
    setVersion((v) => v + 1);
    channel?.postMessage("changed");
  }, [channel]);

  const value = useMemo(() => ({ state, version, changed }), [state, version, changed]);
  return <OffcutContext.Provider value={value}>{children}</OffcutContext.Provider>;
}

export function useOffcut(): Ctx {
  const ctx = useContext(OffcutContext);
  if (!ctx) throw new Error("useOffcut must be used inside OffcutProvider");
  return ctx;
}
