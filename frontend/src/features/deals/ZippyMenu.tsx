import type { DealDetail, DealOptions } from "@/shared/api/generated/model";
import { money } from "@/shared/lib/money";
import { AskZippy } from "@/features/zippy/AskZippy";

/** Zippy on the deal: brief, gaps, follow-ups and meeting updates, and documents drafted from the deal's facts. */
export function ZippyMenu({ deal, options }: { deal: DealDetail; options: DealOptions | undefined }) {
  const stage = options?.stages.find((s) => s.id === deal.stage)?.label ?? deal.stage;
  const documents = (options?.zippy_documents ?? []).map((document) => ({
    label: document.label,
    request: (document.hint ?? document.label)
      .replace(/\{account\}/g, deal.account?.name ?? "this account")
      .replace(/\{stage\}/g, stage)
      .replace(/\{ae\}/g, deal.owner?.name ?? "unassigned")
      .replace(/\{value\}/g, deal.value !== null ? money(deal.value, deal.currency) : "not set"),
  }));
  return <AskZippy page={{ type: "deal", id: deal.id, label: deal.name }} documents={documents} />;
}
