import { Plus } from "lucide-react";
import { useState } from "react";

import { AccountResearch } from "../AccountResearch";
import type { AccountDetail, AccountPatch } from "@/shared/api/generated/model";
import { InlineEdit, Tooltip } from "@/shared/ui";

type BriefField = "account_thesis" | "why_now" | "beacon_angle" | "outbound_summary" | "rep_feedback" | "description";

// The story of the account, in the order a rep reads it before a call.
const BRIEF: { field: BriefField; label: string; prompt: string }[] = [
  { field: "account_thesis", label: "Thesis", prompt: "Why this account fits Beacon" },
  { field: "why_now", label: "Why now", prompt: "The trigger: funding, hiring, a migration, a new leader" },
  { field: "beacon_angle", label: "Angle", prompt: "How Beacon helps them specifically" },
  { field: "outbound_summary", label: "Outbound summary", prompt: "What's been tried so far and how they responded" },
  { field: "rep_feedback", label: "Rep feedback", prompt: "Notes from calls and meetings" },
  { field: "description", label: "About the company", prompt: "What they do" },
];

interface Props {
  account: AccountDetail;
  canEdit: boolean;
  canAct: boolean;
  save: (field: Exclude<keyof AccountPatch, "version">, value: string | null) => Promise<unknown>;
}

/** The brief, editable in place. Filled fields only; one note says when any of it predates the agents. */
export function AccountBrief({ account, canEdit, canAct, save }: Props) {
  const [adding, setAdding] = useState<BriefField[]>([]);
  const filled = BRIEF.filter(({ field }) => account[field]?.trim());
  const shown = BRIEF.filter(({ field }) => account[field]?.trim() || adding.includes(field));
  const empty = BRIEF.filter(({ field }) => !account[field]?.trim() && !adding.includes(field));
  const older = filled.some(({ field }) => !["manual", "linkedin"].includes(account.provenance[field]?.source ?? ""));

  return (
    <section data-tour="account-brief" aria-label="Brief" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-xs font-medium tracking-wide text-fg-subtle uppercase">Brief</h2>
        {older ? (
          <Tooltip content="From the old research or an import, not typed by a person, so it may be out of date.">
            <span className="text-xs text-fg-subtle">Older research · from before the agents</span>
          </Tooltip>
        ) : null}
      </div>
      {shown.map(({ field, label, prompt }) => (
        <div key={field}>
          <h3 className="text-xs font-medium text-fg-muted">{label}</h3>
          <InlineEdit kind="textarea" label={label} emptyLabel={prompt} value={account[field]} readOnly={!canEdit} onSave={(value) => save(field, value)} />
        </div>
      ))}
      {canEdit && empty.length ? (
        <div className="flex flex-wrap gap-x-3 gap-y-1">
          {empty.map(({ field, label }) => (
            <button key={field} type="button" className="inline-flex items-center gap-1 text-xs text-fg-muted hover:text-fg hover:underline" onClick={() => setAdding([...adding, field])}>
              <Plus aria-hidden className="size-3" /> Add {label.toLowerCase()}
            </button>
          ))}
        </div>
      ) : null}
      {!shown.length && !canEdit ? <p className="text-sm text-fg-subtle">Nothing written yet.</p> : null}
      <AccountResearch account={{ id: account.id, name: account.name }} canAct={canAct} />
    </section>
  );
}
