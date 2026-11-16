import { useQueryClient } from "@tanstack/react-query";
import { Wallet } from "lucide-react";
import { useState } from "react";

import { getListMarketingCampaignsQueryKey, useListMarketingCampaigns } from "@/shared/api/generated/marketing-campaigns/marketing-campaigns";
import {
  getListMarketingBudgetMovesQueryKey,
  getMarketingCampaignSpendQueryKey,
  useApproveMarketingBudgetMove,
  useDropMarketingBudgetMove,
  useListMarketingBudgetMoves,
  useMarketingCampaignSpend,
  useProposeMarketingBudgetMove,
} from "@/shared/api/generated/marketing-budget/marketing-budget";
import { useAuth } from "@/shared/session/auth";
import { Button, Card, CardHeader, EmptyState, Field, Input, Select, Skeleton, Textarea, toast } from "@/shared/ui";

const num = (value: string | number | null | undefined, currency: string) => (value == null ? "none yet" : `${currency} ${Number(value).toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);

/** Ad spend from the LinkedIn and Reddit exports against each campaign's cap, and budget moves between caps: marketing proposes, an admin approves. Nothing is spent or enforced here. */
export function BudgetPanel() {
  const { isAdmin } = useAuth();
  const spend = useMarketingCampaignSpend({ query: { retry: false } });
  const moves = useListMarketingBudgetMoves({ query: { retry: false } });
  const campaigns = useListMarketingCampaigns({ query: { retry: false } });
  const propose = useProposeMarketingBudgetMove();
  const approve = useApproveMarketingBudgetMove();
  const drop = useDropMarketingBudgetMove();
  const queryClient = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [f, setF] = useState({ from: "", to: "", amount: "", reason: "" });
  const set = (key: keyof typeof f) => (event: { target: { value: string } }) => setF((prev) => ({ ...prev, [key]: event.target.value }));

  if (spend.isError) return null; // other roles are refused (403)
  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: getMarketingCampaignSpendQueryKey() });
    await queryClient.invalidateQueries({ queryKey: getListMarketingBudgetMovesQueryKey() });
    await queryClient.invalidateQueries({ queryKey: getListMarketingCampaignsQueryKey() });
  };
  const run = async (action: () => Promise<unknown>, failure: string) => {
    try {
      await action();
      await refresh();
    } catch {
      toast.error(failure);
    }
  };
  const rows = spend.data?.items ?? [];
  const list = moves.data?.items ?? [];
  const options = campaigns.data?.items ?? [];

  return (
    <Card className="min-w-0">
      <CardHeader
        title={
          <span className="inline-flex items-center gap-2">
            <Wallet aria-hidden className="size-4 text-fg-muted" /> Spend and budget moves
          </span>
        }
        actions={
          <Button size="sm" variant="ghost" onClick={() => setAdding((on) => !on)}>
            {adding ? "Cancel" : "Propose a move"}
          </Button>
        }
      />
      {adding ? (
        <form
          aria-label="Propose budget move"
          className="grid gap-3 border-b border-line-subtle px-4 py-3 md:grid-cols-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (!f.from || !f.to || !f.amount) return;
            void run(async () => {
              await propose.mutateAsync({ data: { from_campaign_id: f.from, to_campaign_id: f.to, amount: f.amount, reason: f.reason.trim() || null } });
              setF({ from: "", to: "", amount: "", reason: "" });
              setAdding(false);
            }, "Couldn't propose that. Pick two different campaigns in the same currency and an amount above zero.");
          }}
        >
          <Field label="Take from">
            <Select value={f.from} onChange={set("from")}>
              <option value="">Pick a campaign</option>
              {options.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.currency})
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Move to">
            <Select value={f.to} onChange={set("to")}>
              <option value="">Pick a campaign</option>
              {options.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.currency})
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Amount">
            <Input inputMode="decimal" value={f.amount} onChange={set("amount")} />
          </Field>
          <Field label="Why">
            <Textarea rows={2} value={f.reason} onChange={set("reason")} />
          </Field>
          <div className="flex items-end">
            <Button type="submit" size="sm" variant="primary" disabled={!f.from || !f.to || !f.amount || propose.isPending}>
              Propose move
            </Button>
          </div>
        </form>
      ) : null}
      {spend.isLoading ? (
        <Skeleton className="m-4 h-16" />
      ) : !rows.length ? (
        <EmptyState title="No campaigns to compare yet" description="Spend shows once a campaign has a cap and an ads export matches its name." />
      ) : (
        <ul className="divide-y divide-line-subtle">
          {rows.map((r) => (
            <li key={r.campaign_id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2 text-sm">
              <span className="min-w-[12rem] flex-1 break-words font-medium text-fg">{r.name}</span>
              <span className={`text-xs ${r.over_cap ? "font-medium text-danger" : "text-fg-muted"}`}>
                {r.budget_cap == null ? "No cap" : `Cap ${num(r.budget_cap, r.currency)}`} · Spent {num(r.spent, r.currency)}
                {r.percent_used != null ? ` (${r.percent_used}%)` : ""}
                {r.remaining != null ? ` · ${Number(r.remaining) < 0 ? "Over by" : "Left"} ${num(Math.abs(Number(r.remaining)), r.currency)}` : ""}
              </span>
              {r.other_currencies.length ? <span className="basis-full text-xs text-fg-muted">Rows in {r.other_currencies.join(", ")} are not added in.</span> : null}
            </li>
          ))}
        </ul>
      )}
      {spend.data ? <p className="border-t border-line-subtle px-4 py-2 text-xs text-fg-muted">{spend.data.rule}</p> : null}
      <div className="border-t border-line-subtle px-4 py-2 text-sm font-medium text-fg">Budget moves</div>
      {!list.length ? (
        <p className="px-4 pb-3 text-sm text-fg-muted">No moves proposed.</p>
      ) : (
        <ul className="divide-y divide-line-subtle">
          {list.map((m) => (
            <li key={m.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2 text-sm">
              <span className="min-w-[12rem] flex-1 break-words text-fg">
                {num(m.amount, m.currency)} from {m.from_name} to {m.to_name}
              </span>
              <span className="rounded-full border border-line-subtle px-2 py-0.5 text-xs text-fg-muted">{m.status}</span>
              {m.reason ? <span className="basis-full text-xs text-fg-muted">{m.reason}</span> : null}
              {m.status === "proposed" ? (
                <>
                  {isAdmin ? (
                    <Button size="sm" variant="ghost" aria-label={`Approve move from ${m.from_name} to ${m.to_name}`} disabled={approve.isPending} onClick={() => void run(() => approve.mutateAsync({ moveId: m.id }), "Couldn't approve. Both campaigns need a cap, and the first cannot go below what it has spent.")}>
                      Approve
                    </Button>
                  ) : null}
                  <Button size="sm" variant="ghost" aria-label={`Drop move from ${m.from_name} to ${m.to_name}`} disabled={drop.isPending} onClick={() => void run(() => drop.mutateAsync({ moveId: m.id }), "Couldn't drop that move.")}>
                    Drop
                  </Button>
                </>
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
