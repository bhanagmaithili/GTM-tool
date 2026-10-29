import type { ProspectHistoryEntry, ProspectOptions } from "@/shared/api/generated/model";
import { useGetProspectHistory } from "@/shared/api/generated/prospects/prospects";
import { formatDate, formatDateTime, formatStoredTime, humanize } from "@/shared/lib/format";
import { labelOf } from "@/shared/lib/picklists";
import { Button, EmptyState, ErrorState, Skeleton, Tag } from "@/shared/ui";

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
  events: "Event tags",
};

// How a classic write was made, as the activity log recorded it. "app" is the usual case, so it has no tag.
const VIA_LABELS: Record<string, string> = {
  upload: "CSV upload",
  bulk: "Bulk action",
  assignment: "Assignment",
  marketing: "Marketing Inbound",
  system: "Automatic",
  backfill: "Before the log started",
  extension: "Chrome extension",
};

const fieldName = (field: string) => FIELD_NAMES[field] ?? humanize(field);

/** The year only when it isn't this one: backfilled adds go back a long way. */
function when(iso: string): string {
  return new Date(iso).getFullYear() === new Date().getFullYear() ? formatDateTime(iso) : formatDate(iso);
}

function show(field: string, value: unknown, options: ProspectOptions | undefined): string {
  if (value === null || value === undefined || value === "") return "empty";
  if (Array.isArray(value)) return value.length ? value.map((item) => (typeof item === "object" ? JSON.stringify(item) : String(item))).join(", ") : "empty";
  const list = LABELLED[field];
  if (list && typeof value === "string") return labelOf(options?.[list], value) ?? value;
  if (typeof value === "string") return formatStoredTime(value) ?? value;
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}

function headline(entry: ProspectHistoryEntry, options: ProspectOptions | undefined): string {
  const named = entry.actor?.name ?? entry.actor_name;
  const who = named ?? "The system";
  const changes = entry.changes ?? {};
  switch (entry.kind) {
    case "created":
      if (!named && entry.via === "backfill") return "Added before the activity log started; who added it wasn't recorded";
      return `${who} added the prospect`;
    case "deleted":
      return `${who} deleted the prospect`;
    case "note":
      return `${who} added a note`;
    case "status": {
      const change = changes.account_status as { to?: string } | undefined;
      return `${who} moved them to ${labelOf(options?.statuses, change?.to) ?? "no status"}`;
    }
    default:
      return `${who} changed ${Object.keys(changes).map(fieldName).join(", ").toLowerCase()}`;
  }
}

function Entry({ entry, options }: { entry: ProspectHistoryEntry; options: ProspectOptions | undefined }) {
  const via = entry.via ? VIA_LABELS[entry.via] : undefined;
  return (
    <li className="py-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="text-sm text-fg">{headline(entry, options)}</span>
        <span className="flex items-center gap-2 text-xs text-fg-muted">
          {via ? <Tag>{via}</Tag> : null}
          {when(entry.occurred_at)}
        </span>
      </div>
      {entry.kind === "changed" ? (
        <ul className="mt-1 space-y-0.5 text-xs text-fg-muted">
          {Object.entries(entry.changes ?? {}).map(([field, change]) => (
            <li key={field} className="break-words">
              <span className="font-medium text-fg">{fieldName(field)}</span>: {show(field, change.from, options)} → {show(field, change.to, options)}
            </li>
          ))}
        </ul>
      ) : null}
      {entry.note ? (
        <p className={entry.kind === "note" ? "mt-1 text-sm break-words whitespace-pre-line text-fg" : "mt-1 text-xs text-fg-muted"}>{entry.note}</p>
      ) : null}
      {entry.reason ? <p className="mt-1 text-xs text-fg-muted">Reason: {entry.reason}</p> : null}
    </li>
  );
}

/**
 * Who added, changed or deleted the prospect and when, from any writer: these screens, classic code
 * and jobs. It merges the audit log with the classic activity log, so a change both recorded shows once.
 */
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
