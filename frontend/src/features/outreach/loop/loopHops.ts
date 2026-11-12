import type { LoopState } from "@/shared/api/generated/model";

export type Hop = { label: string; done: string | null; reason: string };

/** The ledger on a card. Absent when the step was never expected. */
export const loopOf = (item: object): LoopState | null => (item as { loop?: LoopState | null }).loop ?? null;

export function hopsOf(loop: LoopState, hours: number): Array<Hop & { state: "ok" | "warn" | "later" }> {
  const answered = Boolean(loop.acked_at) || Boolean(loop.observed_at) || Boolean(loop.confirmed_at);
  const saw = Boolean(loop.observed_at) || Boolean(loop.confirmed_at);
  const over = loop.status === "unreachable" || loop.status === "expired" || loop.status === "closed";
  const hops: Hop[] = [
    { label: "CRM to Watchtower", done: answered ? "received" : null, reason: over ? "Watchtower did not answer" : "waiting for Watchtower to answer" },
    { label: "Watchtower saw it", done: saw ? "" : null, reason: loop.status === "expired" ? `expired: not seen in ${hours} h` : "Watchtower has not seen it yet" },
    { label: "CRM confirmed", done: loop.confirmed_at ? "" : null, reason: "waiting for the CRM to confirm" },
  ];
  let first = true;
  return hops.map((hop) => {
    if (hop.done !== null) return { ...hop, state: "ok" as const };
    const state = first ? ("warn" as const) : ("later" as const);
    first = false;
    return { ...hop, state };
  });
}
