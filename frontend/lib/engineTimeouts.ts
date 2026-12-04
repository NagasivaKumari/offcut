/**
 * How long the browser waits for each kind of engine request, and how long the Next.js proxy waits for the engine.
 *
 * Requests reach the engine through the `/api/*` rewrite in next.config.ts. Next 15.3.3 aborts a proxied request
 * after `experimental.proxyTimeout` ms (30 000 when unset) and answers 500, which cut requests that the browser was
 * still willing to wait for. The proxy timeout is therefore the longest browser timeout: the browser gives up on its
 * own timer, and the proxy never cuts a request earlier than the browser would.
 */
export const ENGINE_TIMEOUT_MS = Object.freeze({
  /** Every request without its own timeout. */
  default: 30_000,
  /** POST /v2/ideas: a search of several design families, each checked by the placer and validator. */
  ideas: 90_000,
  /** POST /v2/proposals/evaluate and /v2/proposals/verify. */
  proposals: 120_000,
  /** POST /v2/ai/discover/run: at most two provider calls of up to 90 s each (the approved routing), then the verifier. */
  aiRun: 240_000,
});

/** `experimental.proxyTimeout` for next.config.ts: bounded, and equal to the longest browser timeout. */
export const PROXY_TIMEOUT_MS: number = Math.max(...Object.values(ENGINE_TIMEOUT_MS));
