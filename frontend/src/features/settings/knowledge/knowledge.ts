import type { KnowledgeSource, KnowledgeSourceAudienceItem } from "@/shared/api/generated/model";
import type { TagColor } from "@/shared/ui";

export type Audience = KnowledgeSourceAudienceItem;

export const AUDIENCES: { value: Audience; label: string }[] = [
  { value: "everyone", label: "Everyone" },
  { value: "sdr", label: "SDRs" },
  { value: "ae", label: "AEs" },
  { value: "leadership", label: "Leadership" },
];

const GOOGLE = /^https?:\/\/(docs|drive)\.google\.com\/((document|spreadsheets|presentation|file)\/d\/|open\?id=)[\w-]{10,}/;

export function isGoogleLink(url: string): boolean {
  return GOOGLE.test(url.trim());
}

/** Everyone covers every role, so it stands alone; clearing the last role goes back to everyone. */
export function toggleAudience(current: Audience[], value: Audience): Audience[] {
  if (value === "everyone") return ["everyone"];
  const roles = current.filter((item) => item !== "everyone");
  const next = roles.includes(value) ? roles.filter((item) => item !== value) : [...roles, value];
  return next.length ? next : ["everyone"];
}

export function audienceLabel(values: string[]): string {
  return AUDIENCES.filter((item) => values.includes(item.value))
    .map((item) => item.label)
    .join(", ");
}

/** What Zippy does with a source, in a few words. */
export function briefState(source: KnowledgeSource): { label: string; color: TagColor; hint: string } {
  if (source.mode === "lookup") return { label: "Searched", color: "gray", hint: "Zippy searches it when a question needs it." };
  if (!source.has_brief) return { label: "Needs a summary", color: "amber", hint: "Too long to keep in mind as it is: summarise it or write the notes by hand." };
  if (source.brief_stale) return { label: "Notes out of date", color: "amber", hint: "The document changed since its notes were written." };
  return { label: "Always in mind", color: "green", hint: "Zippy reads its notes before every answer, and searches the rest." };
}

/** A file's bytes as base64, for the JSON upload. */
export async function toBase64(file: Blob): Promise<string> {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (let start = 0; start < bytes.length; start += 0x8000) binary += String.fromCharCode(...bytes.subarray(start, start + 0x8000));
  return btoa(binary);
}
