import { cn } from "@/shared/lib/cn";

/** All plus the seven categories, each with its channel count. The same strip on the Overview and on the Channel types view. */
export function CategoryTabs({ categories, counts, total, value, onChange }: { categories: string[]; counts: Record<string, number>; total: number; value: string; onChange: (category: string) => void }) {
  const tabs = [{ key: "", label: "All", n: total }, ...categories.map((c) => ({ key: c, label: c, n: counts[c] ?? 0 }))];
  return (
    <div role="tablist" aria-label="Category" className="flex flex-wrap gap-1.5">
      {tabs.map((t) => (
        <button key={t.key} type="button" role="tab" aria-selected={value === t.key} onClick={() => onChange(t.key)}
          className={cn("rounded-full border px-3 py-1 text-xs", value === t.key ? "border-accent bg-accent/10 font-medium text-fg" : "border-line-subtle bg-surface text-fg-muted hover:text-fg")}>
          {t.label} <span className="tabular-nums text-fg-subtle">{t.n}</span>
        </button>
      ))}
    </div>
  );
}
