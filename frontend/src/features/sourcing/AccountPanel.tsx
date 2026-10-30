import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { useGetSourcingAccount } from "@/shared/api/generated/sourcing/sourcing";
import { Badge, Dialog, ErrorState, KeyValue, Skeleton, Tag } from "@/shared/ui";
import { LinkedText } from "./LinkedText";
import { tierColor, verdictTone } from "./runLabels";

interface PastDeal {
  name?: string;
  stage?: string;
  stage_entered?: string | null;
  owner?: string | null;
  last_activity?: string | null;
  lost_reason?: string | null;
  lost_reason_detail?: string | null;
  notes?: string | null;
  stages?: { stage?: string; date?: string | null; reason?: string | null }[];
}
interface PastSourcing {
  motion?: string;
  status?: string;
  ignore_reason?: string | null;
  review_after?: string | null;
}

function Block({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="border-t border-line-subtle px-5 py-3">
      <h3 className="mb-1.5 text-xs font-medium text-fg-muted">{title}</h3>
      {children}
    </section>
  );
}

function humanKey(key: string): string {
  const spaced = key.replace(/_/g, " ").replace(/\b(icp|ps|si|hq|id|url)\b/g, (word) => word.toUpperCase());
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

// The database doesn't keep a JSON object's order, so what matters most is put first; anything Studio adds follows, by name.
const RESEARCH_ORDER = ["reason", "verdict", "tier", "icp_fit", "intent", "confidence", "lead_package", "motion", "route", "fit_type", "category", "hq_country", "employees", "money", "personas", "key_signals", "careers", "source_id", "source_url", "channel"];

function researchEntries(research: Record<string, unknown>): [string, unknown][] {
  const rank = (key: string) => (RESEARCH_ORDER.includes(key) ? RESEARCH_ORDER.indexOf(key) : RESEARCH_ORDER.length);
  return Object.entries(research).sort(([one], [other]) => rank(one) - rank(other) || one.localeCompare(other));
}

/** Any research value, readable: Studio may add fields, and they should show without a deploy. */
function ResearchValue({ value }: { value: unknown }): ReactNode {
  if (value === null || value === undefined || value === "") return <span className="text-fg-subtle">None</span>;
  if (Array.isArray(value)) {
    if (!value.length) return <span className="text-fg-subtle">None</span>;
    return (
      <ul className="flex flex-col gap-0.5">
        {value.map((item, index) => (
          <li key={index} className="min-w-0 break-words">
            <ResearchValue value={item} />
          </li>
        ))}
      </ul>
    );
  }
  if (typeof value === "object") {
    return (
      <dl className="flex flex-col gap-0.5">
        {Object.entries(value as Record<string, unknown>).map(([key, item]) => (
          <div key={key} className="min-w-0 break-words">
            <dt className="inline text-fg-muted">{humanKey(key)}: </dt>
            <dd className="inline">
              <ResearchValue value={item} />
            </dd>
          </div>
        ))}
      </dl>
    );
  }
  if (typeof value === "boolean") return <>{value ? "Yes" : "No"}</>;
  return <LinkedText text={String(value)} />;
}

function PastContext({ context }: { context: { deals?: PastDeal[]; sourcing?: PastSourcing[] } }) {
  return (
    <Block title="Past context">
      <div className="flex flex-col gap-2 text-sm">
        {(context.deals ?? []).map((deal, index) => (
          <div key={index} className="min-w-0 break-words">
            <p className="font-medium text-fg">
              {deal.name}: {deal.stage}
              {deal.stage_entered ? ` since ${deal.stage_entered}` : ""}
            </p>
            <p className="text-xs text-fg-muted">
              {[deal.owner ? `Owner ${deal.owner}` : null, deal.last_activity ? `Last activity ${deal.last_activity}` : null, deal.lost_reason ? `Reason: ${humanKey(deal.lost_reason)}` : null].filter(Boolean).join(" · ")}
            </p>
            {deal.lost_reason_detail ? <p className="text-xs text-fg-muted">{deal.lost_reason_detail}</p> : null}
            {deal.notes ? <p className="text-xs text-fg-muted">{deal.notes}</p> : null}
            {deal.stages?.length ? <p className="text-xs text-fg-subtle">{deal.stages.map((stage) => `${stage.stage} ${stage.date ?? ""}`.trim()).join(" → ")}</p> : null}
          </div>
        ))}
        {(context.sourcing ?? []).map((decision, index) => (
          <p key={index} className="text-xs text-fg-muted">
            Sourcing ({decision.motion}): {decision.status ? humanKey(decision.status) : "unknown"}
            {decision.ignore_reason ? `, ${humanKey(decision.ignore_reason)}` : ""}
            {decision.review_after ? `, review after ${decision.review_after}` : ""}
          </p>
        ))}
      </div>
    </Block>
  );
}

/** One researched account in full. Reviewing it (approve, ignore, comment) comes with the review loop. */
export function AccountPanel({ accountId, onClose }: { accountId: string | null; onClose: () => void }) {
  const query = useGetSourcingAccount(accountId ?? "", { query: { enabled: Boolean(accountId) } });
  const account = query.data;
  const notes = (account?.routing_notes ?? []) as { motion?: string; reason?: string | null; routed_from?: string | null }[];
  return (
    <Dialog open={accountId !== null} onOpenChange={(open) => !open && onClose()} side="right" title={account?.company_name ?? "Researched account"} description={account?.domain}>
      {query.isLoading ? <Skeleton className="m-5 h-64" /> : null}
      {query.error ? <ErrorState title="This account didn't load" /> : null}
      {account ? (
        <div className="-mx-5 min-w-0">
          <div className="flex flex-wrap gap-1.5 px-5 pb-3">
            {account.tier ? <Tag color={tierColor(account.tier)}>Tier {account.tier}</Tag> : null}
            {account.verdict ? <Badge tone={verdictTone(account.verdict)}>{account.verdict}</Badge> : null}
            {account.is_test ? <Tag color="purple">Test</Tag> : null}
            {account.returning ? <Tag color="teal">Returning</Tag> : null}
            {account.possible_duplicate ? <Badge tone="warning">Possible duplicate</Badge> : null}
          </div>
          {account.past_context ? <PastContext context={account.past_context} /> : null}
          {account.possible_duplicate ? (
            <Block title="Possible duplicate of">
              {account.duplicate_of_id ? (
                <Link to={`/accounts/${account.duplicate_of_id}`} className="text-sm text-accent hover:underline">
                  {account.duplicate_of_name ?? "An account in the CRM"}
                </Link>
              ) : (
                <p className="text-sm">{account.duplicate_of_name ?? "A record in the CRM"}</p>
              )}
            </Block>
          ) : null}
          {account.company_id && !account.possible_duplicate ? (
            <Block title="In the CRM">
              <Link to={`/accounts/${account.company_id}`} className="text-sm text-accent hover:underline">
                Open the account
              </Link>
            </Block>
          ) : null}
          {notes.length ? (
            <Block title="Routing">
              <ul className="flex flex-col gap-1 text-sm">
                {notes.map((note, index) => (
                  <li key={index} className="break-words">
                    {note.motion}
                    {note.routed_from ? ` (routed from ${note.routed_from})` : ""}
                    {note.reason ? `: ${note.reason}` : ""}
                  </li>
                ))}
              </ul>
            </Block>
          ) : null}
          <Block title="Research">
            <dl className="flex flex-col gap-1">
              {researchEntries(account.research).map(([key, value]) => (
                <KeyValue key={key} label={humanKey(key)} className="items-start">
                  <ResearchValue value={value} />
                </KeyValue>
              ))}
            </dl>
          </Block>
          {account.research_history.length ? <Block title="Earlier versions"><p className="text-sm">{account.research_history.length} kept with this account.</p></Block> : null}
        </div>
      ) : null}
    </Dialog>
  );
}
