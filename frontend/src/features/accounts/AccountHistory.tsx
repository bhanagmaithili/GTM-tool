import { useGetAccountHistory } from "@/shared/api/generated/accounts/accounts";
import type { AccountOptions, HistoryEntry } from "@/shared/api/generated/model";
import { formatDateTime, formatStoredTime, humanize } from "@/shared/lib/format";
import { Button, EmptyState, ErrorState, Skeleton } from "@/shared/ui";
import { labelFor } from "./labels";

// Fields stored as codes, shown with the same labels as everywhere else.
const LABELLED: Partial<Record<string, "tiers" | "dispositions" | "lanes">> = {
  icp_tier: "tiers",
  disposition: "dispositions",
  recommended_outreach_lane: "lanes",
};

/** A field's name as people know it: the opportunity panel's own labels, else the column name in words. */
function fieldName(field: string, options: AccountOptions | undefined): string {
  return options?.opportunity_fields.find((option) => option.value === field)?.label ?? humanize(field);
}

function show(field: string, value: unknown, options: AccountOptions | undefined): string {
  if (value === null || value === undefined || value === "") return "empty";
  if (Array.isArray(value)) return value.length ? value.join(", ") : "empty";
  const list = LABELLED[field];
  if (list && typeof value === "string") return labelFor(options?.[list], value) ?? value;
  if (typeof value === "string") return formatStoredTime(value) ?? value;
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}

function Entry({ entry, options }: { entry: HistoryEntry; options: AccountOptions | undefined }) {
  const who = entry.actor?.name ?? "The system";
  const changes = entry.changes ?? {};
  let summary: string;
  if (entry.kind === "created") summary = `${who} created the account`;
  else if (entry.kind === "deleted") summary = `${who} deleted the account`;
  else if (entry.kind === "status") {
    const change = changes.account_status as { from?: string; to?: string } | undefined;
    summary = `${who} moved it to ${labelFor(options?.statuses, change?.to) ?? "no status"}`;
  } else summary = `${who} changed ${Object.keys(changes).map((field) => fieldName(field, options)).join(", ").toLowerCase()}`;

  return (
    <li className="py-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="text-sm text-fg">{summary}</span>
        <span className="text-xs text-fg-muted">{formatDateTime(entry.occurred_at)}</span>
      </div>
      {entry.kind === "changed" ? (
        <ul className="mt-1 space-y-0.5 text-xs text-fg-muted">
          {Object.entries(changes).map(([field, change]) => (
            <li key={field}>
              <span className="font-medium text-fg">{fieldName(field, options)}</span>: {show(field, change.from, options)} →{" "}
              {show(field, change.to, options)}
            </li>
          ))}
        </ul>
      ) : null}
      {entry.reason ? <p className="mt-1 text-xs text-fg-muted">Reason: {entry.reason}</p> : null}
    </li>
  );
}

/** Who changed what and when: field edits from any writer, plus status moves with their reasons. */
export function AccountHistory({ accountId, options }: { accountId: string; options: AccountOptions | undefined }) {
  const history = useGetAccountHistory(accountId);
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
