import { useState } from "react";
import { Link } from "react-router-dom";

import type { WorkflowChannelList, WorkflowChannelRow, WorkflowTypeInfo } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { Tag } from "@/shared/ui";
import { CategoryTabs } from "./CategoryTabs";
import { DefaultAgentsBlock } from "./DefaultAgentsBlock";
import { LimitsBlock } from "./LimitsBlock";
import { BrevoSenderRow } from "./BrevoSenderRow";
import { ResearchAutoRow } from "./ResearchAutoRow";
import { SpendCapRow } from "./SpendCapRow";
import { LIMIT_TYPES } from "./limitsCheck";
import { orderCategories } from "./categories";

/** The spec name from the registry (display_name); the plan's own wording can carry extra words such as "(6 sequences)". Falls back to the plan name until the server sends it. */
const shownName = (r: WorkflowChannelRow): string => (r as WorkflowChannelRow & { display_name?: string }).display_name || r.name;

const pill = "max-w-full break-words rounded-full border border-line-subtle bg-surface-overlay px-2 py-0.5 text-xs";

function Chain({ steps }: { steps: string[] }) {
  if (steps.length === 0) return <p className="text-xs text-fg-muted">No steps: a feed with rules</p>;
  return (
    <div className="flex flex-wrap items-center gap-1" aria-label="How a piece of work moves">
      {steps.map((step, n) => <span key={`${step}-${n}`} className="inline-flex items-center gap-1">{n > 0 ? <span aria-hidden className="text-fg-subtle">→</span> : null}<span className={pill}>{step}</span></span>)}
    </div>
  );
}

function Detail({ type, rows, categories, category, total }: { type: WorkflowTypeInfo; rows: WorkflowChannelRow[]; categories: string[]; category: string; total: number }) {
  const mine = rows.filter((r) => r.type_key === type.key);
  const shown = category ? mine.filter((r) => r.category === category) : mine;
  return (
    <section className="flex min-w-0 flex-col gap-4 rounded-lg border border-line-subtle bg-surface p-4" aria-label={type.label}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="min-w-0 break-words text-base font-semibold">{type.label}</h2>
        <Tag color={type.editable ? "green" : "gray"}>{type.editable ? "Editable now" : "Opens in a later phase, read-only"}</Tag>
      </div>
      <p className="break-words text-sm text-fg-muted">Unit of work: {type.unit}</p>
      <div className="flex flex-col gap-1.5"><h3 className="text-xs font-semibold">How a piece of work moves</h3><Chain steps={type.steps} /></div>
      <div className="flex flex-col gap-1.5">
        <h3 className="text-xs font-semibold">What its setup page shows</h3>
        <div className="flex flex-wrap gap-1.5">{type.sections.map((s) => <span key={s} className={pill}>{s}</span>)}</div>
      </div>
      <div className="flex flex-col gap-2">
        <h3 className="text-xs font-semibold">{category ? `${shown.length} ${shown.length === 1 ? "channel" : "channels"} in ${category}` : `${mine.length} of ${total} channels use this type`}</h3>
        {categories.filter((c) => !category || c === category).map((c) => {
          const inCategory = mine.filter((r) => r.category === c);
          if (inCategory.length === 0) return null;
          return (
            <div key={c} className="flex flex-col gap-1"><span className="text-xs text-fg-subtle">{c}</span>
              <div className="flex flex-wrap gap-1.5">{inCategory.map((r) => <Link key={r.id} to={`/marketing/workflows/channels/${r.id}`} className={cn(pill, "text-accent hover:underline")}>{shownName(r)}</Link>)}</div>
            </div>
          );
        })}
        {shown.length === 0 ? <p className="text-xs text-fg-subtle">None{category ? ` in ${category}` : ""}.</p> : null}
      </div>
      {type.editable && LIMIT_TYPES.includes(type.key) ? <LimitsBlock typeKey={type.key} /> : null}
      {type.editable && LIMIT_TYPES.includes(type.key) ? <SpendCapRow /> : null}
      {type.editable && type.key === "piece" ? <BrevoSenderRow /> : null}
      {type.editable && type.key === "piece" ? <ResearchAutoRow /> : null}
      {type.editable && type.key !== "project" ? <DefaultAgentsBlock typeKey={type.key} /> : null}
      <p className="border-t border-line-subtle pt-2 text-xs text-fg-muted">{type.editable ? "This type's setup can be edited now." : "The setup of this type opens in a later phase. It is shown read-only until then."}</p>
    </section>
  );
}

/** The 13 channel types as a flat list with a count for the chosen category, and the chosen type's page beside it. Everything comes from the registry (the types call and the channels list). */
export function ChannelTypesView({ types, list }: { types: WorkflowTypeInfo[]; list: WorkflowChannelList }) {
  const [category, setCategory] = useState("");
  const [selected, setSelected] = useState(types[0]?.key ?? "");
  const categories = orderCategories(list.categories);
  const counts = Object.fromEntries(categories.map((c) => [c, list.channels.filter((r) => r.category === c).length]));
  // Choosing a category selects the first type that has channels in it, so the page never opens on an empty type.
  const choose = (c: string) => { setCategory(c); const first = types.find((t) => list.channels.some((r) => r.type_key === t.key && (!c || r.category === c))); if (first) setSelected(first.key); };
  const inScope = list.channels.filter((r) => !category || r.category === category);
  const type = types.find((t) => t.key === selected) ?? types[0];
  return (
    <div className="flex flex-col gap-3">
      <CategoryTabs categories={categories} counts={counts} total={list.channels.length} value={category} onChange={choose} />
      <p className="text-sm text-fg-muted">Editable now: {types.filter((t) => t.editable).map((t) => t.label).join(", ")}. The other types open in a later phase and are read-only.</p>
      <div className="grid min-w-0 gap-3 md:grid-cols-[16rem_minmax(0,1fr)]">
        <ul className="flex max-h-[70vh] flex-col gap-1 overflow-y-auto rounded-lg border border-line-subtle bg-surface p-1.5" aria-label="Channel types">
          {types.map((t) => {
            const n = inScope.filter((r) => r.type_key === t.key).length;
            return (
              <li key={t.key}>
                <button type="button" aria-current={type?.key === t.key ? "true" : undefined} onClick={() => setSelected(t.key)}
                  className={cn("flex w-full items-center justify-between gap-2 rounded-md px-2.5 py-1.5 text-left text-sm", type?.key === t.key ? "bg-accent/10 font-medium" : "hover:bg-surface-overlay", n === 0 && "opacity-50", !t.editable && "text-fg-muted")}>
                  <span className="min-w-0 break-words">{t.label}</span><span className="tabular-nums text-xs text-fg-subtle">{n}</span>
                </button>
              </li>
            );
          })}
        </ul>
        {type ? <Detail type={type} rows={list.channels} categories={categories} category={category} total={list.channels.length} /> : null}
      </div>
    </div>
  );
}
