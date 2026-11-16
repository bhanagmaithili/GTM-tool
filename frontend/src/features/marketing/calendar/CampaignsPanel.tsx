import { useQueryClient } from "@tanstack/react-query";
import { Link2, Target } from "lucide-react";
import { useState } from "react";

import { getListMarketingCampaignsQueryKey, useCreateMarketingCampaign, useListMarketingCampaigns, useMakeMarketingCampaignLink } from "@/shared/api/generated/marketing-campaigns/marketing-campaigns";
import { Button, Card, CardHeader, EmptyState, Field, Input, Select, Skeleton, Textarea, toast } from "@/shared/ui";

const money = (cap: string | null | undefined, currency: string) => (cap == null ? "No cap" : `${currency} ${Number(cap).toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);

/** Campaigns: a goal, a budget cap, dates and one tracked link each; briefs and assets belong to one. The cap is a number to compare spend with, nothing enforces it. */
export function CampaignsPanel() {
  const query = useListMarketingCampaigns({ query: { retry: false } });
  const create = useCreateMarketingCampaign();
  const link = useMakeMarketingCampaignLink();
  const queryClient = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [f, setF] = useState({ name: "", goal: "", cap: "", currency: "USD", landing: "", starts: "", ends: "" });
  const set = (key: keyof typeof f) => (event: { target: { value: string } }) => setF((prev) => ({ ...prev, [key]: event.target.value }));

  if (query.isError) return null; // the server refuses other roles (403): the calendar says so, this card stays out of the way
  const items = query.data?.items ?? [];

  const save = async () => {
    try {
      await create.mutateAsync({
        data: { name: f.name, goal: f.goal.trim() || null, budget_cap: f.cap.trim() || null, currency: f.currency, landing_url: f.landing.trim() || null, starts_on: f.starts || null, ends_on: f.ends || null },
      });
      await queryClient.invalidateQueries({ queryKey: getListMarketingCampaignsQueryKey() });
      setF({ name: "", goal: "", cap: "", currency: "USD", landing: "", starts: "", ends: "" });
      setAdding(false);
    } catch {
      toast.error("Couldn't add the campaign. Check the name, the dates, the cap and the address (https://).");
    }
  };
  const copy = async (id: string) => {
    try {
      const made = await link.mutateAsync({ campaignId: id });
      if (!made.link) return void toast.error(made.reason ?? "Add the landing address first.");
      await navigator.clipboard.writeText(made.link);
      toast.success("Tracked link copied");
    } catch {
      toast.error("Couldn't make the tracked link. Try again.");
    }
  };

  return (
    <Card className="min-w-0">
      <CardHeader
        title={
          <span className="inline-flex items-center gap-2">
            <Target aria-hidden className="size-4 text-fg-muted" /> Campaigns
          </span>
        }
        actions={
          <Button size="sm" variant="ghost" onClick={() => setAdding((on) => !on)}>
            {adding ? "Cancel" : "Add campaign"}
          </Button>
        }
      />
      {adding ? (
        <form
          aria-label="Add campaign"
          className="grid gap-3 border-b border-line-subtle px-4 py-3 md:grid-cols-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (f.name.trim()) void save();
          }}
        >
          <Field label="Name">
            <Input value={f.name} onChange={set("name")} />
          </Field>
          <Field label="Landing address (https://)">
            <Input value={f.landing} onChange={set("landing")} placeholder="https://" />
          </Field>
          <Field label="Goal">
            <Textarea rows={2} value={f.goal} onChange={set("goal")} />
          </Field>
          <div className="grid grid-cols-[2fr_1fr] gap-3">
            <Field label="Budget cap">
              <Input inputMode="decimal" value={f.cap} onChange={set("cap")} />
            </Field>
            <Field label="Currency">
              <Select value={f.currency} onChange={set("currency")}>
                {["USD", "GBP", "EUR", "INR"].map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </Select>
            </Field>
          </div>
          <Field label="Starts">
            <Input type="date" value={f.starts} onChange={set("starts")} />
          </Field>
          <Field label="Ends">
            <Input type="date" value={f.ends} onChange={set("ends")} />
          </Field>
          <div className="flex items-end gap-2">
            <Button type="submit" variant="primary" size="sm" disabled={!f.name.trim() || create.isPending}>
              Save campaign
            </Button>
          </div>
        </form>
      ) : null}
      {query.isLoading ? (
        <Skeleton className="m-4 h-16" />
      ) : !items.length ? (
        <EmptyState title="No campaigns yet" description="Add one to give a goal, a budget cap and a tracked link to the briefs and assets inside it." />
      ) : (
        <ul className="divide-y divide-line-subtle">
          {items.map((c) => (
            <li key={c.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2 text-sm">
              <span className="min-w-[12rem] flex-1 break-words font-medium text-fg">{c.name}</span>
              <span className="text-xs text-fg-muted">{[c.status, money(c.budget_cap, c.currency), `${c.briefs} brief${c.briefs === 1 ? "" : "s"}`, `${c.assets} asset${c.assets === 1 ? "" : "s"}`].join(" · ")}</span>
              {c.goal ? <span className="basis-full text-xs text-fg-muted">Goal: {c.goal}</span> : null}
              <Button size="sm" variant="ghost" disabled={link.isPending} onClick={() => void copy(c.id)} aria-label={`Copy tracked link for ${c.name}`}>
                <Link2 /> Copy tracked link
              </Button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
