"use client";

import { useId, useState } from "react";
import { Notice } from "@/components/ui/States";
import type { Candidate } from "@/lib/proposals/reopen";
import { stockClassText } from "@/lib/proposals/describe";

/**
 * LEGACY_STOCK_AMBIGUOUS (W1d design 2.5 point 3): every listed class matches the stored thickness, the categories of
 * the stored group's materials and the stored slot clearance, but the stored record does not settle which one is meant:
 * several match, or the record does not say which cutting process and clearance basis it used. Nothing is compiled
 * until the user picks one. The choice is kept in memory only; nothing is written.
 */
export default function LegacyStockChoice({ candidates, reason, onChoose }: {
  candidates: Candidate[]; reason: "several_match" | "process_not_recorded"; onChoose: (id: string) => void;
}) {
  const id = useId();
  const [pick, setPick] = useState<string | null>(null);
  return (
    <Notice tone="warn" title="Choose the stock class (LEGACY_STOCK_AMBIGUOUS).">
      <p data-testid="legacy-choice-reason">
        This proposal was saved before stock classes existed, when material was grouped by thickness only.{" "}
        {reason === "several_match"
          ? "Several classes now match its thickness, the categories of its material and its slot clearance."
          : "One class matches its thickness, the categories of its material and its slot clearance, but the saved record does not say which cutting process and clearance basis it was made for, so it is not assumed."}{" "}
        Choose the class it is meant for; nothing is compiled until you do, and the choice is not saved.
      </p>
      <fieldset className="field" data-testid="legacy-stock-choice">
        <legend className="sr-only">Stock class</legend>
        {candidates.map((c) => (
          <label key={c.stock_class_id} className="choice">
            <input type="radio" name={`${id}-class`} value={c.stock_class_id} checked={pick === c.stock_class_id}
              onChange={() => setPick(c.stock_class_id)} />
            <span>{stockClassText(c)} <span className="mono small">{c.stock_class_id}</span></span>
          </label>
        ))}
      </fieldset>
      <button type="button" className="btn btn--primary btn--sm" disabled={pick === null} onClick={() => pick && onChoose(pick)}>
        Check against this stock class
      </button>
    </Notice>
  );
}
