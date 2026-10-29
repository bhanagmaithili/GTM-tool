import { BrainCircuit } from "lucide-react";
import type { ReactNode } from "react";

import type { AccountDetail, AccountOptions, AccountPatch } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatNumber, formatRelative, humanize } from "@/shared/lib/format";
import { Button, EmptyState, InlineEdit, Tag } from "@/shared/ui";
import { AccountResearch } from "./AccountResearch";
import { AccountSignals } from "./AccountSignals";
import { AccountEngagementPanel, BuyingCommittee } from "./BuyingCommittee";
import { labelFor, statusColor } from "./labels";
import { SalesBrief } from "./SalesBrief";

type BriefField = "account_thesis" | "why_now" | "beacon_angle" | "outbound_summary" | "rep_feedback" | "description";

// The story of the account, in the order a rep reads it before a call.
const BRIEF: { field: BriefField; label: string; prompt: string }[] = [
  { field: "account_thesis", label: "Account thesis", prompt: "Why this account fits Beacon" },
  { field: "why_now", label: "Why now", prompt: "The trigger: funding, hiring, a migration, a new leader" },
  { field: "beacon_angle", label: "Beacon angle", prompt: "How Beacon helps them specifically" },
  { field: "outbound_summary", label: "Outbound summary", prompt: "What's been tried so far and how they responded" },
  { field: "rep_feedback", label: "Rep feedback", prompt: "Notes from calls and meetings" },
  { field: "description", label: "About the company", prompt: "What they do" },
];

function Highlight({ label, children, onClick, hint }: { label: string; children: ReactNode; onClick?: () => void; hint?: string }) {
  const body = (
    <>
      <span className="text-xs text-fg-muted">{label}</span>
      <span className="mt-1 block text-lg font-semibold tracking-tight text-fg tabular-nums">{children}</span>
      {hint ? <span className="mt-0.5 block truncate text-xs text-fg-subtle">{hint}</span> : null}
    </>
  );
  const box = "rounded-lg border border-line px-3.5 py-3 text-left";
  return onClick ? (
    <button type="button" onClick={onClick} className={cn(box, "transition-colors hover:bg-surface-raised")}>
      {body}
    </button>
  ) : (
    <div className={box}>{body}</div>
  );
}

interface Props {
  account: AccountDetail;
  options: AccountOptions | undefined;
  canEdit: boolean;
  /** Anyone on the team (not view-as) may have AI write the sales brief. */
  canWriteBrief: boolean;
  save: (field: Exclude<keyof AccountPatch, "version">, value: string | null) => Promise<unknown>;
  openTab: (tab: string) => void;
  /** Research the account with AI (free of provider credits); offered while the brief is empty. */
  onResearch?: () => void;
  researching?: boolean;
}

/** At a glance, who's in the deal and why now, then the account brief, every part of it editable in place. */
export function AccountOverview({ account, options, canEdit, canWriteBrief, save, openTab, onResearch, researching }: Props) {
  const visible = BRIEF.filter(({ field }) => canEdit || account[field]?.trim());
  const reason = account.account_status_reason?.trim();
  const score = account.icp_score;

  return (
    <div className="flex flex-col gap-6 py-5">
      <div className="grid grid-cols-2 gap-2.5 xl:grid-cols-4">
        <Highlight label="ICP fit" hint={account.icp_tier ? `${labelFor(options?.tiers, account.icp_tier)} tier` : "Enrich to score"}>
          {score === null ? "—" : (
            <span className="flex items-center gap-2">
              {score}
              <svg aria-hidden viewBox="0 0 100 6" preserveAspectRatio="none" className="h-1.5 flex-1">
                <rect width="100" height="6" rx="3" className="fill-surface-overlay" />
                <rect width={Math.min(Math.max(score, 0), 100)} height="6" rx="3" className="fill-accent" />
              </svg>
            </span>
          )}
        </Highlight>
        <Highlight label="Prospects" hint="People at this account" onClick={() => openTab("prospects")}>
          {formatNumber(account.prospect_count)}
        </Highlight>
        <Highlight label="Deals" hint="Open and closed" onClick={() => openTab("deals")}>
          {formatNumber(account.deal_count)}
        </Highlight>
        <Highlight label="Last touch" hint={account.last_touch_at ? "Call, email, LinkedIn or meeting" : "Nobody has reached out yet"} onClick={() => openTab("activity")}>
          {account.last_touch_at ? formatRelative(account.last_touch_at) : "Never"}
        </Highlight>
      </div>

      {reason ? (
        <div className="flex items-start gap-2 rounded-lg border border-line bg-surface-raised px-3.5 py-2.5 text-sm">
          <Tag color={statusColor(account.account_status)} dot>
            {labelFor(options?.statuses, account.account_status)}
          </Tag>
          <span className="text-fg">{reason}</span>
        </div>
      ) : null}

      <SalesBrief account={{ id: account.id, name: account.name }} canWrite={canWriteBrief} />
      <AccountResearch account={{ id: account.id, name: account.name }} canAct={canWriteBrief} onResearch={canEdit ? onResearch : undefined} researching={researching} />
      <AccountEngagementPanel accountId={account.id} />
      <BuyingCommittee account={{ id: account.id, name: account.name }} openTab={openTab} />
      <AccountSignals account={{ id: account.id, name: account.name }} />

      {canEdit && onResearch && !account.account_thesis?.trim() && !account.why_now?.trim() ? (
        <div className="flex flex-wrap items-center gap-3 rounded-lg border border-dashed border-line px-4 py-3 text-sm">
          <BrainCircuit aria-hidden className="size-5 text-accent" />
          <span className="min-w-0 flex-1 text-fg-muted">No brief yet. Claude can research the company and its prospects and write the thesis, why now and Beacon angle. No Apollo or Hunter credits.</span>
          <Button size="sm" loading={researching} onClick={onResearch}>
            Research with AI
          </Button>
        </div>
      ) : null}

      {visible.length ? (
        <div className="flex flex-col gap-4">
          {visible.map(({ field, label, prompt }) => (
            <section key={field}>
              <h3 className="mb-1 text-xs font-medium text-fg-muted">{label}</h3>
              <InlineEdit kind="textarea" label={label} emptyLabel={prompt} value={account[field]} readOnly={!canEdit} onSave={(value) => save(field, value)} />
            </section>
          ))}
        </div>
      ) : (
        <EmptyState title="No account brief yet" description="The AE or SDR on this account can add the thesis, why now and Beacon angle." />
      )}

      {account.use_case.length || account.events.length ? (
        <div className="flex flex-col gap-2 border-t border-line pt-4 text-sm">
          {account.use_case.length ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="mr-1 w-24 text-fg-muted">Use cases</span>
              {account.use_case.map((value) => (
                <Tag key={value} color="blue">
                  {humanize(value)}
                </Tag>
              ))}
            </div>
          ) : null}
          {account.events.length ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="mr-1 w-24 text-fg-muted">Events</span>
              {account.events.map((value) => (
                <Tag key={value} color="purple">
                  {value}
                </Tag>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
