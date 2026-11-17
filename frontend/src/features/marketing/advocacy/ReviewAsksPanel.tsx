import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { apiFetch } from "@/shared/api/http";
import { formatDate } from "@/shared/lib/format";
import { Button, Tag, toast } from "@/shared/ui";
import { AskOutcomes } from "./AskOutcomes";

const BASE = "/api/v2/advocacy/review-asks";

export interface ReviewAskSettings {
  monthly_on: boolean;
  send_on: boolean;
  links: Record<string, string>;
  slot_ready: boolean;
}
export interface ReviewAskCandidate {
  account: { id: string; name: string };
  owner: { id: string; name: string };
  why: string;
}
export interface AuditRow {
  issue: string;
  account: { id: string; name: string };
  since: string | null;
  days: number;
  detail: string;
}
export interface AskAudit {
  rows: AuditRow[];
  counts: Record<string, number>;
}

const ISSUE: Record<string, string> = { no_outcome: "No outcome", agreed_not_done: "Agreed, not done", cooldown_broken: "Inside the cool-down", approved_not_sent: "Approved, not sent" };
const get = <T,>(path: string) => apiFetch<T>(`${BASE}${path}`, { method: "GET" });

/** Review asks: who may be asked for a review today (draft one for the account owner), whether the monthly check and sending are on, and the audit of asks nobody closed. Nothing is sent from here. */
export function ReviewAsksPanel() {
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState<string | null>(null);
  const settings = useQuery({ queryKey: ["review-ask-settings"], queryFn: () => get<ReviewAskSettings>("/settings"), staleTime: 60_000 });
  const candidates = useQuery({ queryKey: ["review-ask-candidates"], queryFn: () => get<ReviewAskCandidate[]>("/candidates"), staleTime: 60_000 });
  const audit = useQuery({ queryKey: ["review-ask-audit"], queryFn: () => get<AskAudit>("/audit"), staleTime: 60_000 });
  const site = (settings.data && ["g2", "capterra", "gartner"].find((s) => settings.data?.links[s])) ?? null;

  const draft = async (accountId: string) => {
    if (!site) return;
    setBusy(accountId);
    try {
      await apiFetch(`${BASE}/draft`, { method: "POST", body: JSON.stringify({ account_id: accountId, site }), headers: { "Content-Type": "application/json" } });
      toast.success("Drafted. It is in Review and send for the account owner.");
      for (const key of ["review-ask-candidates", "review-ask-audit"]) void queryClient.invalidateQueries({ queryKey: [key] });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't drafted");
    } finally {
      setBusy(null);
    }
  };

  const list = candidates.data ?? [];
  const rows = audit.data?.rows ?? [];
  return (
    <section aria-label="Review asks" className="rounded-lg border border-border bg-surface">
      <div className="flex flex-wrap items-center gap-2 px-4 pt-3">
        <h2 className="text-sm font-medium">Review asks</h2>
        {settings.data ? (
          <>
            <Tag color={settings.data.monthly_on ? "green" : "gray"}>Monthly check {settings.data.monthly_on ? "on" : "off"}</Tag>
            <Tag color={settings.data.send_on ? "green" : "gray"}>Sending {settings.data.send_on ? "on" : "off"}</Tag>
          </>
        ) : null}
      </div>
      <p className="px-4 pt-1 text-sm text-fg-muted">
        Customers with a permission on record and no ask inside the cool-down. A draft goes to the account owner in Review and send, then to Raghav. The owner sends it from their own Gmail once sending is on.
        {settings.data && !site ? " Add a review link first (G2, Capterra or Gartner) to draft." : ""}
      </p>
      {list.length === 0 ? (
        <p className="px-4 py-3 text-sm text-fg-muted">Nobody can be asked today.</p>
      ) : (
        <ul className="flex flex-col divide-y divide-line-subtle">
          {list.map((item) => (
            <li key={item.account.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-sm">
              <span>
                <span className="font-medium">{item.account.name}</span> <span className="text-fg-muted">owner {item.owner.name}</span>
              </span>
              <Button size="sm" variant="secondary" disabled={!site || busy === item.account.id} onClick={() => void draft(item.account.id)}>
                Draft ask
              </Button>
            </li>
          ))}
        </ul>
      )}
      <h3 className="px-4 pt-3 text-sm font-medium">Audit</h3>
      {rows.length === 0 ? (
        <p className="px-4 py-3 text-sm text-fg-muted">Nothing to chase: every ask is closed or recent.</p>
      ) : (
        <ul className="flex flex-col divide-y divide-line-subtle pb-1">
          {rows.map((row, index) => (
            <li key={`${row.account.id}-${row.issue}-${index}`} className="flex flex-col gap-0.5 px-4 py-2 text-sm">
              <span className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{row.account.name}</span>
                <Tag color="amber">{ISSUE[row.issue] ?? row.issue}</Tag>
                {row.since ? <span className="text-fg-muted">since {formatDate(row.since)}</span> : null}
              </span>
              <span className="text-fg-muted">{row.detail}</span>
            </li>
          ))}
        </ul>
      )}
      <AskOutcomes />
    </section>
  );
}
