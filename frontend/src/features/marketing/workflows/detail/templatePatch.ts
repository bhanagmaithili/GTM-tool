import type { ChannelTemplate } from "@/shared/api/generated/model";

/** What a template section reports up while it has unsaved changes: the template fields it changed (steps as the full list) and the researcher (saved with the page's setup). null = nothing pending. The page saves it all with "Save setup". */
export type TemplatePatch = { template?: Partial<ChannelTemplate>; researcher?: string | null };
export type TemplatePatchHandler = (patch: TemplatePatch | null) => void;

/** Two sections each report their own pending change; the page keeps one merged patch. */
export function mergePatch(a: TemplatePatch | null, b: TemplatePatch | null): TemplatePatch | null {
  if (!a && !b) return null;
  return { ...(a?.template || b?.template ? { template: { ...a?.template, ...b?.template } } : {}), ...(a && "researcher" in a ? { researcher: a.researcher } : b && "researcher" in b ? { researcher: b.researcher } : {}) };
}
