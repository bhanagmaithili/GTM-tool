import type { DealOptions, HistoryEntry } from "@/shared/api/generated/model";
import { useGetDealHistory } from "@/shared/api/generated/deals/deals";
import { formatDateTime, formatStoredTime, humanize } from "@/shared/lib/format";
import { labelOf } from "@/shared/lib/picklists";
import { Button, EmptyState, ErrorState, Skeleton } from "@/shared/ui";

const FIELD_NAMES: Record<string, string> = {
  assigned_to_id: "AE",
  sdr_id: "SDR",
  company_id: "Account",
  close_date_est: "Date of meeting",
  close_date: "Close date",
  priority_tag: "Priority",
  commit_to_deal: "Committed",
  next_step_due_at: "Next step due",
  qualification_reason: "Qualification criteria",
  use_case: "Use cases",
  currency_code: "Currency",
  is_marketing_lead: "Marketing lead",
  name_confirmed: "Name marked right",
};

const fieldName = (field: string) => FIELD_NAMES[field] ?? (field.startsWith("MEDDPICC") ? field : humanize(field));
// "changed value, MEDDPICC Champion, AE": acronyms keep their capitals mid-sentence.
const inSentence = (field: string) => {
  const name = fieldName(field);
  return /^[A-Z]{2,}/.test(name) ? name : name.toLowerCase();
};

function show(field: string, value: unknown, options: DealOptions | undefined): string {
  if (value === null || value === undefined || value === "") return "empty";
  if (field === "company_id") return "another account";
  if (field === "name_confirmed") return "yes";
  if (Array.isArray(value)) return value.length ? value.join(", ") : "empty";
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (field === "source" && typeof value === "string") return labelOf(options?.sources, value) ?? value;
  if (typeof value === "string") return formatStoredTime(value) ?? value;
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}

function Entry({ entry, options }: { entry: HistoryEntry; options: DealOptions | undefined }) {
  const who = entry.actor?.name ?? "The system";
  const changes = entry.changes ?? {};
  const stage = (id: unknown) => options?.stages.find((s) => s.id === id)?.label ?? (id ? humanize(String(id)) : "no stage");
  let summary: string;
  if (entry.kind === "created") summary = `${who} created the deal`;
  else if (entry.kind === "deleted") summary = `${who} deleted the deal`;
  else if (entry.kind === "status") {
    const change = changes.stage as { from?: unknown; to?: unknown } | undefined;
    summary = `${who} moved it from ${stage(change?.from)} to ${stage(change?.to)}`;
  } else summary = `${who} changed ${Object.keys(changes).map(inSentence).join(", ")}`;

  return (
    <li className="py-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="text-sm text-fg">{summary}</span>
        <span className="text-xs text-fg-muted">{formatDateTime(entry.occurred_at)}</span>
      </div>
      {entry.kind === "changed" ? (
        <ul className="mt-1 space-y-0.5 text-xs text-fg-muted">
          {Object.entries(changes).map(([field, change]) => (
            <li key={field} className="break-words">
              <span className="font-medium text-fg">{fieldName(field)}</span>: {show(field, change.from, options)} → {show(field, change.to, options)}
            </li>
          ))}
        </ul>
      ) : null}
      {entry.reason ? <p className="mt-1 text-xs text-fg-muted">Reason: {entry.reason}</p> : null}
    </li>
  );
}

/** Who changed what and when, from either app: stage moves with close reasons, owners, value, MEDDPICC. */
export function DealHistory({ dealId, options }: { dealId: string; options: DealOptions | undefined }) {
  const history = useGetDealHistory(dealId);
  if (history.isLoading) return <Skeleton className="my-3 h-24 w-full" />;
  if (history.error) return <ErrorState title="Couldn't load history" action={<Button onClick={() => void history.refetch()}>Try again</Button>} />;
  if (!history.data?.length) return <EmptyState title="No changes recorded yet" description="Edits made from now on are listed here with who made them." />;
  return (
    <ul className="divide-y divide-line-subtle">
      {history.data.map((entry, index) => (
        <Entry key={`${entry.occurred_at}-${index}`} entry={entry} options={options} />
      ))}
    </ul>
  );
}
