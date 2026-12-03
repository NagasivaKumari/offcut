"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError, checkCompatibility, checkHealth, getDesign, getDesigns, getIdeas,
  type CompatibilityResult, type DesignDetail, type DesignSummary, type IdeasResult, type PlanSettings,
} from "./api";
import { useOffcut } from "./data/OffcutProvider";
import { payloadsFor } from "./materials";
import type { ActivityEvent, OffcutStore, ProjectList, ListResult, ProposalBatch, RemnantList, ScrapLock } from "./storage";
import { StorageError } from "./storage";

export type Query<T> =
  | { status: "loading" }
  | { status: "error"; error: string }
  | { status: "ready"; data: T };

function message(e: unknown, fallback: string): string {
  return e instanceof StorageError || e instanceof ApiError ? e.message : fallback;
}

/** Runs a read against the store and re-runs it after every write. */
function useStoreQuery<T>(read: (s: OffcutStore) => Promise<T>, key = ""): Query<T> {
  const { state, version } = useOffcut();
  const [q, setQ] = useState<Query<T>>({ status: "loading" });
  const readRef = useRef(read);
  readRef.current = read;
  useEffect(() => {
    if (state.status === "error") {
      setQ({ status: "error", error: state.error });
      return;
    }
    if (state.status !== "ready") return;
    let alive = true;
    readRef.current(state.store).then(
      (data) => alive && setQ({ status: "ready", data }),
      (e: unknown) => alive && setQ({ status: "error", error: message(e, "Could not read browser storage.") }),
    );
    return () => {
      alive = false;
    };
  }, [state, version, key]);
  return q;
}

export const useScraps = (): Query<ListResult> => useStoreQuery((s) => s.scraps.list());
export const useProjects = (): Query<ProjectList> => useStoreQuery((s) => s.projects.list());
export const useActivity = (): Query<ActivityEvent[]> => useStoreQuery((s) => s.activity.list(20));
export const usePreferences = (): Query<PlanSettings> => useStoreQuery((s) => s.preferences.get());
export const useProposalBatch = (): Query<ProposalBatch | null> => useStoreQuery((s) => s.proposals.get());
export const useRemnants = (): Query<RemnantList> => useStoreQuery((s) => s.remnants.list());
/** Whether saved plans or remnants refer to a scrap, which locks what describes its stock. Re-read after every write. */
export const useScrapLock = (id: string): Query<ScrapLock> => useStoreQuery((s) => s.scraps.lock(id), id);

/** The opened store for writes, or null while it is opening or unavailable. */
export function useStore(): { store: OffcutStore | null; changed: () => void } {
  const { state, changed } = useOffcut();
  return { store: state.status === "ready" ? state.store : null, changed };
}

/** Object URL for a scrap photo; revoked when the component unmounts or the photo changes. */
export function useScrapImage(scrapId: string, version: string | null | undefined): string | null {
  const { store } = useStore();
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!version || !store) {
      setUrl(null);
      return;
    }
    let alive = true;
    let created: string | null = null;
    store.scraps.getImage(scrapId).then(
      (blob) => {
        if (!alive || !blob) return;
        created = URL.createObjectURL(blob);
        setUrl(created);
      },
      () => alive && setUrl(null),
    );
    return () => {
      alive = false;
      if (created) URL.revokeObjectURL(created);
    };
  }, [scrapId, version, store]);
  return url;
}

export type AsyncState<T> = Query<T> & { retry: () => void };

function useAsync<T>(load: () => Promise<T>, key: string): AsyncState<T> {
  const [state, setState] = useState<Query<T>>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  const loadRef = useRef(load);
  loadRef.current = load;
  useEffect(() => {
    let alive = true;
    setState({ status: "loading" });
    loadRef.current().then(
      (data) => alive && setState({ status: "ready", data }),
      (err: unknown) => alive && setState({ status: "error", error: message(err, "Something went wrong.") }),
    );
    return () => {
      alive = false;
    };
  }, [key, attempt]);
  const retry = useCallback(() => setAttempt((a) => a + 1), []);
  return { ...state, retry } as AsyncState<T>;
}

export function useDesigns(): AsyncState<DesignSummary[]> {
  return useAsync(getDesigns, "designs");
}

export function useDesign(id: string): AsyncState<DesignDetail> {
  return useAsync(() => getDesign(id), `design:${id}`);
}

/** Materials sent to the engine for inventory-wide checks: every available scrap. */
function useInventoryPayload() {
  const scraps = useScraps();
  const prefs = usePreferences();
  const ready = scraps.status === "ready" && prefs.status === "ready";
  const materials = ready ? payloadsFor(scraps.data.scraps.map((s) => s.id), scraps.data.scraps, 12) : [];
  const key = ready ? JSON.stringify([materials, prefs.data]) : "";
  return { scraps, prefs, ready, materials, key };
}

export type IdeasState =
  | { status: "loading"; scrapCount: number }
  | { status: "no_material" }
  | { status: "error"; error: string }
  | { status: "ready"; data: IdeasResult };

const ideasCache = new Map<string, IdeasResult>();

/**
 * Everything the user can make from their available scraps: designs generated
 * from their measurements plus registered designs, each checked by the engine.
 */
export function useIdeas(): IdeasState & { retry: () => void } {
  const { scraps, prefs, ready, materials, key } = useInventoryPayload();
  const [state, setState] = useState<IdeasState>({ status: "loading", scrapCount: 0 });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (scraps.status === "error") return setState({ status: "error", error: scraps.error });
    if (!ready || prefs.status !== "ready") return;
    if (!materials.length) return setState({ status: "no_material" });
    const hit = ideasCache.get(key);
    if (hit) return setState({ status: "ready", data: hit });
    let alive = true;
    setState({ status: "loading", scrapCount: materials.length });
    getIdeas(materials.slice(0, 50), prefs.data).then(
      (data) => {
        ideasCache.set(key, data);
        if (alive) setState({ status: "ready", data });
      },
      (e: unknown) => alive && setState({ status: "error", error: message(e, "Ideas could not be worked out.") }),
    );
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- keyed on content
  }, [key, ready, scraps.status, attempt]);

  return { ...state, retry: () => setAttempt((a) => a + 1) };
}

const designCache = new Map<string, Promise<DesignDetail>>();

function fetchDesign(id: string): Promise<DesignDetail> {
  let p = designCache.get(id);
  if (!p) {
    p = getDesign(id);
    designCache.set(id, p);
    p.catch(() => designCache.delete(id));
  }
  return p;
}

/** A design by ID: from the registry list, or fetched (generated designs are not in the list). */
export function useDesignById(id: string | null | undefined): DesignSummary | undefined {
  const designs = useDesigns();
  const listed = designs.status === "ready" && id ? designs.data.find((d) => d.id === id) : undefined;
  const [fetched, setFetched] = useState<DesignSummary | undefined>(undefined);
  useEffect(() => {
    if (!id || listed || designs.status === "loading") return;
    let alive = true;
    fetchDesign(id).then((d) => alive && setFetched(d), () => alive && setFetched(undefined));
    return () => {
      alive = false;
    };
  }, [id, listed, designs.status]);
  return listed ?? (fetched?.id === id ? fetched : undefined);
}

export type DesignFit =
  | { status: "loading" }
  | { status: "no_material" }
  | { status: "error"; error: string }
  | { status: "ready"; result: CompatibilityResult; materialIds: string[] };

/** The engine's verdict for one design against all available scraps. */
export function useDesignFit(designId: string): DesignFit {
  const { scraps, prefs, ready, materials, key } = useInventoryPayload();
  const [fit, setFit] = useState<DesignFit>({ status: "loading" });
  useEffect(() => {
    if (scraps.status === "error") return setFit({ status: "error", error: scraps.error });
    if (!ready || prefs.status !== "ready") return;
    if (!materials.length) return setFit({ status: "no_material" });
    let alive = true;
    setFit({ status: "loading" });
    checkCompatibility({ design_id: designId, materials: materials.slice(0, 50), settings: prefs.data }).then(
      (result) => {
        if (!alive) return;
        const p = result.placement;
        const used = p ? [...new Set(p.sheets.filter((s) => s.parts_placed > 0).map((s) => s.material_id))] : [];
        setFit({ status: "ready", result, materialIds: used });
      },
      (e: unknown) => alive && setFit({ status: "error", error: message(e, "The fit check failed.") }),
    );
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- keyed on content
  }, [key, designId, ready, scraps.status]);
  return fit;
}

export function useBackendHealth(): boolean | null {
  const [up, setUp] = useState<boolean | null>(null);
  useEffect(() => {
    let alive = true;
    const run = () => checkHealth().then((v) => alive && setUp(v));
    run();
    const t = setInterval(run, 30000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, []);
  return up;
}
