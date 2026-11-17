import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { apiFetch } from "@/shared/api/http";
import { useMe } from "@/shared/session/me";
import { Button, Input, Switch, Tag, toast } from "@/shared/ui";

// TODO(Build): swap these hand-typed types and calls for the generated hooks once the OpenAPI client is regenerated.
const SETTINGS_URL = "/api/v2/advocacy/review-asks/settings";
const SITES = [
  { key: "g2", label: "G2" },
  { key: "capterra", label: "Capterra" },
  { key: "gartner", label: "Gartner" },
] as const;

export interface ReviewAskSettingsView {
  monthly_on: boolean;
  send_on: boolean;
  agent_on: boolean;
  won_rule_on: boolean;
  won_days: number;
  links: Record<string, string>;
  slot_ready: boolean;
  standard_wording: string;
}
type Change = Partial<Pick<ReviewAskSettingsView, "monthly_on" | "send_on" | "agent_on" | "won_rule_on" | "won_days">> & { links?: Record<string, string> };

const ROWS = [
  { key: "monthly_on", label: "Monthly check", help: "Drafts up to 10 review asks on the 1st of the month, for customers with a permission on record. It never sends anything." },
  { key: "send_on", label: "Sending", help: "Lets the account owner send an approved ask one-to-one from their inbox. Off means nothing is sent." },
  { key: "won_rule_on", label: "Closed Won rule", help: "Only a customer with a Closed Won deal at least this many days old is asked. Off means any customer with a permission on record can be asked." },
  { key: "agent_on", label: "Agent wording", help: "Asks Studio for the wording of a draft (tags only, never a customer name). Off means the standard wording is used." },
] as const;

/** The tracked link as the customer would get it: the review page with its source on it (utm_source = the site). */
export function previewLink(base: string, site: string): string {
  try {
    const url = new URL(base);
    for (const key of [...url.searchParams.keys()]) if (key.startsWith("utm_")) url.searchParams.delete(key);
    url.searchParams.set("utm_source", site);
    url.searchParams.set("utm_medium", "review_ask");
    url.searchParams.set("utm_campaign", "review_ask");
    return url.toString();
  } catch {
    return "";
  }
}

/** Admin card for the review ask: the three switches in plain words, the review page on each site, and the standard wording. Nobody but an admin can change a thing; nothing is sent from here. */
export function ReviewAskSettings() {
  const queryClient = useQueryClient();
  const me = useMe();
  const admin = Boolean(me.data?.is_admin);
  const settings = useQuery({ queryKey: ["review-ask-settings"], queryFn: () => apiFetch<ReviewAskSettingsView>(SETTINGS_URL, { method: "GET" }), staleTime: 60_000 });
  const [links, setLinks] = useState<Record<string, string>>({});
  const [showWording, setShowWording] = useState(false);
  const [confirmSend, setConfirmSend] = useState(false);
  const [days, setDays] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: (change: Change) => apiFetch<ReviewAskSettingsView>(SETTINGS_URL, { method: "PUT", body: JSON.stringify(change), headers: { "Content-Type": "application/json" } }),
    onSuccess: (data) => {
      queryClient.setQueryData(["review-ask-settings"], data);
      setConfirmSend(false);
      toast.success("Saved");
    },
    onError: (error) => toast.error(error instanceof Error ? error.message : "That wasn't saved"),
  });

  const data = settings.data;
  if (!data) return null;
  const toggle = (key: (typeof ROWS)[number]["key"], next: boolean) => {
    if (key === "send_on" && next) return setConfirmSend(true);
    save.mutate({ [key]: next });
  };
  const linkOf = (site: string) => links[site] ?? data.links[site] ?? "";

  return (
    <section aria-label="Review ask settings" className="rounded-lg border border-border bg-surface">
      <div className="flex flex-wrap items-center gap-2 px-4 pt-3">
        <h2 className="text-sm font-medium">Review ask settings</h2>
        {!admin ? <Tag color="gray">Read only: an admin changes these</Tag> : null}
      </div>
      <ul className="flex flex-col divide-y divide-line-subtle">
        {ROWS.map((row) => (
          <li key={row.key} className="flex items-start justify-between gap-3 px-4 py-2 text-sm">
            <span>
              <span className="font-medium">{row.label}</span>
              <span className="block text-fg-muted">{row.help}</span>
              {row.key === "won_rule_on" && data.won_rule_on ? (
                <span className="mt-1 flex items-center gap-2 text-fg-muted">
                  Days since won
                  <Input aria-label="Days since the deal was won" className="w-20" type="number" min={1} max={730} value={days ?? String(data.won_days)} disabled={!admin} onChange={(event) => setDays(event.target.value)} />
                  {admin ? (
                    <Button size="sm" variant="secondary" disabled={save.isPending || days === null || Number(days) === data.won_days || !(Number(days) >= 1 && Number(days) <= 730)} onClick={() => save.mutate({ won_days: Number(days) }, { onSuccess: () => setDays(null) })}>
                      Save days
                    </Button>
                  ) : null}
                </span>
              ) : null}
              {row.key === "agent_on" && data.agent_on && !data.slot_ready ? <span className="block text-fg-muted">Studio's slot is not ready yet, so the standard wording is still used.</span> : null}
            </span>
            <Switch label={row.label} checked={data[row.key]} disabled={!admin || save.isPending} onChange={(next) => toggle(row.key, next)} />
          </li>
        ))}
      </ul>
      {confirmSend ? (
        <div role="alert" className="mx-4 mb-2 rounded-md border border-border bg-surface-overlay p-3 text-sm">
          <p>External sends are held until Rakesh approves. Turn sending on only after his word.</p>
          <div className="mt-2 flex gap-2">
            <Button size="sm" variant="primary" disabled={save.isPending} onClick={() => save.mutate({ send_on: true })}>
              Turn sending on
            </Button>
            <Button size="sm" variant="secondary" onClick={() => setConfirmSend(false)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : null}
      <h3 className="px-4 pt-2 text-sm font-medium">Where a customer leaves the review</h3>
      <div className="flex flex-col gap-3 px-4 py-2">
        {SITES.map(({ key, label }) => {
          const value = linkOf(key);
          return (
            <div key={key} className="flex flex-col gap-1">
              <div className="flex gap-2">
                <Input aria-label={`${label} review page`} placeholder={`https://… the ${label} review page`} value={value} disabled={!admin} onChange={(event) => setLinks((old) => ({ ...old, [key]: event.target.value }))} />
                {admin ? (
                  <Button size="sm" variant="secondary" disabled={save.isPending || value === (data.links[key] ?? "")} onClick={() => save.mutate({ links: { [key]: value.trim() } })}>
                    Save
                  </Button>
                ) : null}
              </div>
              {value && previewLink(value, key) ? <span className="break-all text-xs text-fg-muted">The customer gets: {previewLink(value, key)}</span> : null}
            </div>
          );
        })}
      </div>
      <div className="px-4 pb-3">
        <Button size="sm" variant="secondary" aria-expanded={showWording} onClick={() => setShowWording((open) => !open)}>
          {showWording ? "Hide the standard wording" : "Preview the standard wording"}
        </Button>
        {showWording ? <pre className="mt-2 whitespace-pre-wrap rounded-md bg-surface-overlay p-3 text-sm">{data.standard_wording}</pre> : null}
      </div>
    </section>
  );
}
