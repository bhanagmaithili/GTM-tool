import type { CaptureBody, Rating } from "./api";

const RATING_OF: Record<string, Rating> = { P1: "hot", P2: "warm", P3: "cold" };
const text = (value: unknown, max: number): string | null => (typeof value === "string" && value.trim() ? value.trim().slice(0, max) : null);

/** What the scanner page may hand over, checked field by field: it is outside code, so nothing in it is trusted as it came. Null when it is not a lead we can save. */
export function leadFrom(data: unknown): CaptureBody | null {
  const box = data as { source?: unknown; type?: unknown; lead?: Record<string, unknown> } | null;
  if (!box || box.source !== "zippy-scan" || box.type !== "lead-saved" || !box.lead || typeof box.lead !== "object") return null;
  const name = text(box.lead.name, 240);
  if (!name) return null;
  return { name, company: text(box.lead.company, 200), title: text(box.lead.title, 200), email: text(box.lead.email, 320), note: text(box.lead.note, 4000), rating: RATING_OF[String(box.lead.priority)] ?? "warm", source: "scan" };
}
