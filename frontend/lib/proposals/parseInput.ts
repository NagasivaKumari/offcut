/**
 * Turns pasted text into a list of proposal objects. Accepts `{"proposals": [...]}`, a bare array,
 * or a single proposal object. Structure is not judged here: the engine does that and reports
 * each problem with numbers. This only guards size and shape so a bad paste fails early and clearly.
 */

import { isRec } from "../guards";

export const MAX_PROPOSALS = 10;
export const MAX_INPUT_BYTES = 200 * 1024;

export type ParseResult = { ok: true; proposals: unknown[] } | { ok: false; error: string };

export function parseProposalInput(text: string): ParseResult {
  const trimmed = text.trim();
  if (!trimmed) return { ok: false, error: "Paste proposal JSON first, or load the sample proposals." };
  if (new TextEncoder().encode(trimmed).length > MAX_INPUT_BYTES) {
    return { ok: false, error: `The pasted text is larger than ${MAX_INPUT_BYTES / 1024} KB.` };
  }
  // Assistants often wrap JSON in a code fence; strip one if present.
  const fenced = /^```(?:json)?\s*([\s\S]*?)\s*```$/i.exec(trimmed);
  const body = fenced ? fenced[1] : trimmed;
  let value: unknown;
  try {
    value = JSON.parse(body);
  } catch (e) {
    const why = e instanceof SyntaxError ? ` (${e.message})` : "";
    return { ok: false, error: `This is not valid JSON${why}.` };
  }
  const list = Array.isArray(value) ? value : isRec(value) && Array.isArray(value.proposals) ? value.proposals : isRec(value) ? [value] : null;
  if (!list) return { ok: false, error: "Expected a proposal object, a list of proposals, or {\"proposals\": [...]}." };
  if (list.length === 0) return { ok: false, error: "The list contains no proposals." };
  if (list.length > MAX_PROPOSALS) {
    return { ok: false, error: `At most ${MAX_PROPOSALS} proposals can be checked at once; this has ${list.length}.` };
  }
  return { ok: true, proposals: list };
}
