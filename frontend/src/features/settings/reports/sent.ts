import type { SendResult } from "@/shared/api/legacyReports";

/** What a send did, in words: who got it, and why anyone didn't. */
export function describeSend(results: SendResult[] | undefined): { ok: boolean; title: string; detail?: string } {
  const all = results ?? [];
  const sent = all.filter((result) => result.status === "sent");
  const failed = all.filter((result) => result.status !== "sent");
  const reason = failed.map((result) => result.error || result.status).filter(Boolean)[0];
  if (!all.length) return { ok: false, title: "Nothing was sent", detail: "The report has no recipients." };
  if (!sent.length) return { ok: false, title: "Not sent", detail: reason };
  const who = sent.length === 1 && sent[0].to ? sent[0].to : `${sent.length} people`;
  return failed.length ? { ok: false, title: `Sent to ${who}; ${failed.length} not sent`, detail: reason } : { ok: true, title: `Sent to ${who}` };
}
