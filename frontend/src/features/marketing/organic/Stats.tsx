export interface StatItem { value: string; label: string }

/** The numbers row at the top of a page: one big figure and its label each. */
export function Stats({ label, items }: { label: string; items: StatItem[] }) {
  return (
    <div aria-label={label} className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
      {items.map((s) => (
        <div key={s.label} className="rounded-lg border border-line p-3">
          <b className="block text-2xl font-semibold tabular-nums">{s.value}</b>
          <span className="text-xs text-fg-muted">{s.label}</span>
        </div>
      ))}
    </div>
  );
}
