import type { ResearchSource } from "@/shared/api/generated/model";

/** Where a CRM or knowledge source opens in the app. */
export function recordHref(source: ResearchSource): string | null {
  const ref = source.ref;
  if (!ref) return null;
  return { prospect: `/prospects/${ref.id}`, account: `/accounts/${ref.id}`, deal: `/deals/${ref.id}`, meeting: `/meetings/${ref.id}`, knowledge: "/settings/knowledge" }[ref.type];
}
