import type { LoopState } from "@/shared/api/generated/model";

export type Hop = { label: string; done: string; pending: string };

/** The ledger on a card. Absent when the step was never expected. */
export const loopOf = (item: object): LoopState | null => (item as { loop?: LoopState | null }).loop ?? null;

/** Three numbered steps, each with a clear state: done (green tick), the first not done (amber), later ones (muted). */
export function hopsOf(loop: LoopState, hours: number): Array<{ label: string; text: string; state: "ok" | "warn" | "later" }> {
  const answered = Boolean(loop.acked_at) || Boolean(loop.observed_at) || Boolean(loop.confirmed_at);
  const saw = Boolean(loop.observed_at) || Boolean(loop.confirmed_at);
  const over = loop.status === "unreachable" || loop.status === "expired" || loop.status === "closed";
  const steps = [
    { label: "1 Sent to Watchtower", ok: answered, done: "received", pending: over ? "no answer" : "waiting" },
    { label: "2 Seen on LinkedIn", ok: saw, done: "seen", pending: loop.status === "expired" ? `not seen in ${hours} h` : "not yet" },
    { label: "3 Confirmed in CRM", ok: Boolean(loop.confirmed_at), done: "confirmed", pending: "waiting" },
  ];
  let first = true;
  return steps.map((step) => {
    if (step.ok) return { label: step.label, text: step.done, state: "ok" as const };
    const state = first ? ("warn" as const) : ("later" as const);
    first = false;
    return { label: step.label, text: step.pending, state };
  });
}
