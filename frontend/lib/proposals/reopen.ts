"use client";

import { useMemo } from "react";
import type { ProposalResult, StockClasses, VerifyRequest } from "../api";
import { bindProposal, establishStoredStock, rebindStock, type LegacyConversion, type LegacyRejection } from "../storage/legacyBatch";
import type { ProposalBatch } from "../storage/proposalRepository";
import { useStockClasses } from "./useStockClasses";

export type Candidate = StockClasses["groups"][number];

export type ReopenState =
  | { status: "absent" }                                            // not in the saved check, or nothing to verify
  | { status: "cannot_convert"; rejections: LegacyRejection[] }
  | { status: "loading" }                                           // reading the stock classes for rebinding
  | { status: "error"; error: string; retry: () => void }
  | { status: "out_of_date"; reason: string }
  | { status: "refused"; reason: string }                          // stored stock not established: no binding, no choice
  | { status: "choose"; candidates: Candidate[]; reason: "several_match" | "process_not_recorded" }
  | { status: "ready"; request: VerifyRequest; legacyDesignId: string | null; rebound: { label: string; category: string } | null };

/**
 * What to verify again when a saved proposal is opened (W1d design 2.5 and 3.2).
 *  - A row saved since W1d: the saved proposal with its saved options. Options go with flat-sheet/2 only (the server
 *    refuses them for flat-sheet/1), and the saved design ID must still match.
 *  - A flat-sheet/2 proposal from a W1c row: the converted proposal (legacyBatch.ts), bound to a stock class of the
 *    batch's own materials by `rebindStock`: thickness, category and process must all match (`classMatches`). Missing or
 *    inconsistent stored metadata is refused; no match is out of date; otherwise the user chooses (`chosen`, kept in
 *    memory only), because a W1c record never records the process kind or basis. Nothing is verified before a binding.
 *    Its design ID changes, so none is sent; the old one is kept.
 */
export function useReopenRequest(batch: ProposalBatch | null, saved: ProposalResult | undefined, chosen: string | null): ReopenState {
  const legacy: LegacyConversion | null | undefined = batch?.legacy && saved ? batch.legacy[saved.index] : undefined;
  const needsClasses = legacy?.status === "converted";
  const classes = useStockClasses(needsClasses && batch ? batch.materials : null);
  return useMemo<ReopenState>(() => {
    if (!batch || !saved || !saved.proposal || !saved.design_id) return { status: "absent" };
    const v2 = saved.schema === "flat-sheet/2";
    if (legacy === undefined || legacy === null) {
      return {
        status: "ready", legacyDesignId: null, rebound: null,
        request: { proposal: saved.proposal, materials: batch.materials, settings: batch.settings,
                   compile_options: v2 ? batch.compile_options : null, design_id: saved.design_id },
      };
    }
    if (legacy.status === "cannot_convert") return { status: "cannot_convert", rejections: legacy.rejections };
    if (classes.state.status === "idle" || classes.state.status === "loading") return { status: "loading" };
    if (classes.state.status === "error") return { status: "error", error: classes.state.error, retry: classes.reload };
    const binding = rebindStock(establishStoredStock(saved, batch.response.stock_groups.groups, batch.materials), classes.state.data);
    let target: Candidate | undefined;
    if (binding.status === "refused") return { status: "refused", reason: binding.reason };
    if (binding.status === "out_of_date") return { status: "out_of_date", reason: binding.reason };
    if (binding.status === "ambiguous") {
      // only a class from the matching set can be chosen; anything else waits for a valid choice
      target = binding.candidates.find((c) => c.stock_class_id === chosen);
      if (!target) return { status: "choose", candidates: binding.candidates, reason: binding.reason };
    } else {
      target = classes.state.data.groups.find((g) => g.stock_class_id === binding.stock_class_id) as Candidate | undefined;
      if (!target) return { status: "out_of_date", reason: "The bound stock class is not in this inventory." };
    }
    return {
      status: "ready", legacyDesignId: legacy.legacy_design_id, rebound: { label: target.group, category: target.category },
      request: { proposal: bindProposal(legacy.proposal, target.stock_class_id), materials: batch.materials, settings: batch.settings,
                 compile_options: batch.compile_options ? { min_feature_mm: batch.compile_options.min_feature_mm } : null },
    };
    // classes.reload is stable for a state; the state object carries what changes
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [batch, saved, legacy, classes.state, chosen]);
}
