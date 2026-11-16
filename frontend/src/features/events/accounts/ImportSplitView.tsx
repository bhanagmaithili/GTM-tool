import type { ImportSplit } from "@/shared/api/generated/model";

function Counts({ title, note, rows, tour }: { title: string; note: string; rows: { key: string; label: string; count: number }[]; tour: string }) {
  return (
    <div className="flex flex-col gap-1" data-tour={tour}>
      <h4 className="text-xs font-medium text-fg">
        {title} <span className="font-normal text-fg-muted">{note}</span>
      </h4>
      <dl className="grid grid-cols-1 gap-x-3 gap-y-1 text-sm sm:grid-cols-2">
        {rows.map((row) => (
          <div key={row.key} className="flex min-w-0 items-baseline justify-between gap-2 rounded-md bg-surface-overlay px-2 py-1">
            <dt className="min-w-0 text-xs break-words text-fg-muted">{row.label}</dt>
            <dd className="font-medium text-fg tabular-nums">{row.count}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

/**
 * What is in the list, before anything is sent to review. Groups are exclusive (each company is in exactly one, so they add up); flags are not (a company can carry several).
 * Counted with the same rules the review queue uses.
 */
export function ImportSplitView({ split }: { split: ImportSplit }) {
  return (
    <section className="flex flex-col gap-3 rounded-md border border-line p-3" aria-label="What is in this list" data-tour="event-import-split">
      <h3 className="text-sm font-medium text-fg">
        What is in this list <span className="font-normal text-fg-muted">· {split.considered} to send · {split.matched} matched · {split.not_in_crm} not in the CRM yet</span>
      </h3>
      <Counts title="Groups" note="each company is in one" rows={split.groups} tour="event-import-groups" />
      <Counts title="Flags" note="a company can have several" rows={split.flags} tour="event-import-flags" />
    </section>
  );
}
