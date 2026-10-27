import type { HistoryEntry, ProspectOptions } from "@/shared/api/generated/model";
import { useGetProspectHistory } from "@/shared/api/generated/prospects/prospects";
import { formatDateTime, humanize } from "@/shared/lib/format";
import { labelOf } from "@/shared/lib/picklists";
import { Button, EmptyState, ErrorState, Skeleton } from "@/shared/ui";

// Fields stored as codes, shown with the same labels as everywhere else.
const LABELLED: Partial<Record<string, keyof Omit<ProspectOptions, "events">>> = {
  account_status: "statuses",
  persona: "personas",
  sequence_status: "sequence_statuses",
  call_disposition: "call_outcomes",
  linkedin_status: "linkedin_statuses",
};

const FIELD_NAMES: Record<string, string> = {
  assigned_to_id: "AE",
  sdr_id: "SDR",
  account_status: "Status",
  account_status_reason: "Status reason",
  company_id: "Account",
  linkedin_url: "LinkedIn",
  next_followup_at: "Next follow-up",
  additional_phones: "Other phones",
};

const fieldName = (field: string) => FIELD_NAMES[field] ?? humanize(field);

function show(field: string, value: unknown, options: ProspectOptions | undefined): string {
  if (value === null || value === undefined || value === "") return "empty";
  if (Array.isArray(value)) return value.length ? value.map((item) => (typeof item === "object" ? JSON.stringify(item) : String(item))).join(", ") : "empty";
  const list = LABELLED[field];
  if (list && typeof value === "string") return labelOf(options?.[list], value) ?? value;
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}

function Entry({ entry, options }: { entry: HistoryEntry; options: ProspectOptions | undefined }) {
  const who = entry.actor?.name ?? "The system";
  const changes = entry.changes ?? {};
  let summary: string;
  if (entry.kind === "created") summary = `${who} added the prospect`;
  else if (entry.kind === "deleted") summary = `${who} deleted the prospect`;
  else if (entry.kind === "status") {
    const change = changes.account_status as { to?: string } | undefined;
    summary = `${who} moved them to ${labelOf(options?.statuses, change?.to) ?? "no status"}`;
  } else summary = `${who} changed ${Object.keys(changes).map(fieldName).join(", ").toLowerCase()}`;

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

/** Who changed what and when, from any writer, plus status moves with their reasons. */
export function ProspectHistory({ prospectId, options }: { prospectId: string; options: ProspectOptions | undefined }) {
  const history = useGetProspectHistory(prospectId);
  if (history.isLoading) return <Skeleton className="my-3 h-24 w-full" />;
  if (history.error) {
    return <ErrorState title="Couldn't load history" action={<Button onClick={() => void history.refetch()}>Try again</Button>} />;
  }
  if (!history.data?.length) {
    return <EmptyState title="No changes recorded yet" description="Edits made from now on are listed here with who made them." />;
  }
  return (
    <ul className="divide-y divide-line-subtle">
      {history.data.map((entry, index) => (
        <Entry key={`${entry.occurred_at}-${index}`} entry={entry} options={options} />
      ))}
    </ul>
  );
}
