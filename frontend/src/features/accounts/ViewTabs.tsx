import type { ReactNode } from "react";
import { Link } from "react-router-dom";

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
  /** Admins' link to the data-quality queue. */
  dataIssues?: boolean;
  /** The person's own saved views, beside these. */
  children?: ReactNode;
}

/** The accounts a person starts from, each with its count. Fixed in code; a person's own views sit beside them. */
export function ViewTabs({ views, counts, active, edited, onPick, onReset, dataIssues, children }: Props) {
  const shown = views.filter((view) => !view.hideWhenZero || view.id === active || counts[view.id]);
  return (
    <div data-tour="accounts-views" className="flex items-center gap-3 overflow-x-auto px-4 pt-2 md:px-6">
      <Segmented
        label="Which accounts"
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
      {/* On a phone the tabs scroll, so the view someone is on stays in sight ahead of them. */}
      <div className="flex shrink-0 items-center gap-3 max-md:order-first">{children}</div>
      {dataIssues ? (
        <Link to="/accounts/review" data-tour="accounts-data-issues" className="ml-auto shrink-0 text-xs text-fg-muted hover:text-fg hover:underline">
          Data issues →
        </Link>
      ) : null}
    </div>
  );
}
