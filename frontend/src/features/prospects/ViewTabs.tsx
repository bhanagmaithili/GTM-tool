import { formatNumber } from "@/shared/lib/format";
import { Segmented } from "@/shared/ui";
import type { View } from "./views";

interface Props {
  views: View[];
  counts: Partial<Record<string, number>>;
  active: string;
  edited: boolean;
  onPick: (view: View) => void;
  onReset: () => void;
}

/** The people someone starts from, each with its count. Fixed in code, not saved views. */
export function ViewTabs({ views, counts, active, edited, onPick, onReset }: Props) {
  const shown = views.filter((view) => !view.hideWhenZero || view.id === active || counts[view.id]);
  return (
    <div data-tour="prospects-views" className="flex items-center gap-3 overflow-x-auto px-4 pt-2 md:px-6">
      <Segmented
        label="Which people"
        options={shown.map((view) => {
          const count = counts[view.id];
          return { value: view.id, label: count === undefined ? view.label : `${view.label} ${formatNumber(count)}` };
        })}
        value={active}
        onChange={(id) => {
          const view = views.find((option) => option.id === id);
          if (view) onPick(view);
        }}
      />
      {edited ? (
        <button type="button" onClick={onReset} className="shrink-0 text-xs text-fg-muted hover:text-fg hover:underline">
          Edited · Reset view
        </button>
      ) : null}
    </div>
  );
}
