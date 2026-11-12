/**
 * The page's side of the closed loop with Watchtower (12 Nov 2026). The bridge content script runs on this origin, marks the page with
 * `data-beacon-extension="watchtower/<version>"` and, from 0.4.9, `data-beacon-loop="1"`, and relays messages posted on this window. Only ids, an
 * address and times cross: never message text and never a token.
 */
import type { Expectation } from "@/shared/api/generated/model";

export const MIN_LOOP_VERSION = "0.4.9";
export const ACK_WAIT_MS = 2000;

/** 0.10.0 beats 0.9.0: numeric, part by part. */
export function compareVersions(a: string, b: string): number {
  const left = a.split(".").map((part) => Number.parseInt(part, 10) || 0);
  const right = b.split(".").map((part) => Number.parseInt(part, 10) || 0);
  for (let i = 0; i < Math.max(left.length, right.length); i += 1) {
    const difference = (left[i] ?? 0) - (right[i] ?? 0);
    if (difference !== 0) return difference < 0 ? -1 : 1;
  }
  return 0;
}

/** Watchtower 0.4.9 or later says so on the page. Without it (no extension, an older one) the page does nothing new. */
export function loopAvailable(doc: Document = document): boolean {
  const root = doc.documentElement;
  const found = /^watchtower\/(\d+(?:\.\d+){0,3})$/.exec(root.getAttribute("data-beacon-extension") ?? "");
  return Boolean(found) && compareVersions(found![1], MIN_LOOP_VERSION) >= 0 && root.getAttribute("data-beacon-loop") === "1";
}

export interface Ack {
  version?: string;
  queued?: number;
}

const newId = (): string => (typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(16).slice(2)}`);

/** Messages from the bridge are ours only when this window posted them on this origin. */
function fromBridge(event: MessageEvent): Record<string, unknown> | null {
  if (event.source !== window || event.origin !== window.location.origin) return null;
  const data = event.data as Record<string, unknown> | null;
  return data && typeof data === "object" && data.beacon === "watchtower" && data.v === 1 ? data : null;
}

/** Posts the expectation to Watchtower and waits for its ack: the ack, or null when nothing answered in 2 seconds. Never throws. */
export function postExpectation(expectation: Expectation, wait: number = ACK_WAIT_MS): Promise<Ack | null> {
  return new Promise((resolve) => {
    const id = newId();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const finish = (ack: Ack | null) => {
      window.removeEventListener("message", onMessage);
      if (timer) clearTimeout(timer);
      resolve(ack);
    };
    const onMessage = (event: MessageEvent) => {
      const data = fromBridge(event);
      if (!data || data.type !== "expect_ack" || data.reply_to !== id) return;
      finish(data.ok === true ? { version: typeof data.version === "string" ? data.version : undefined, queued: typeof data.queued === "number" ? data.queued : undefined } : null);
    };
    try {
      window.addEventListener("message", onMessage);
      timer = setTimeout(() => finish(null), wait);
      const { id: expectationId, draft_id, kind, address, created_at, expires_at } = expectation;
      window.postMessage({ beacon: "watchtower", v: 1, id, type: "expect", expectation: { id: expectationId, draft_id, kind, address, created_at, expires_at } }, window.location.origin);
    } catch {
      finish(null);
    }
  });
}

/** Calls `handler` with the expectation id each time Watchtower says it dropped one. Returns the way to stop listening. */
export function onExpectClosed(handler: (expectationId: string) => void): () => void {
  const listener = (event: MessageEvent) => {
    const data = fromBridge(event);
    if (data?.type === "expect_closed" && typeof data.expectation_id === "string") handler(data.expectation_id);
  };
  window.addEventListener("message", listener);
  return () => window.removeEventListener("message", listener);
}
