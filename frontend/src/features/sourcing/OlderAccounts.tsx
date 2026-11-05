import { useQueryClient } from "@tanstack/react-query";
import { CheckCheck, Download, Flame, History } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { approveOlderAccounts, dropOlderAccount, getListOlderAccountsQueryKey, nudgeOlderAccountOwners, olderAccountNotNow, useListOlderAccounts } from "@/shared/api/generated/migration/migration";
import type { OlderAccount } from "@/shared/api/generated/model";
import { datedFilename, downloadCsv, toCsv } from "@/shared/lib/csv";
import { formatDay, formatRelative, humanize } from "@/shared/lib/format";
import { Badge, Button, Dialog, EmptyState, ErrorState, Field, Input, Skeleton, Tag, toast } from "@/shared/ui";
import { NudgeDialog } from "./NudgeDialog";
import { RequalifyTag } from "./RequalifyTag";
import { useOlderFilters } from "./OlderFilters";
import { reportError } from "./useRefreshSourcing";

const MARKETING_LEAD = "new_stage_18";
const stageLabel = (stage: string) => (stage === MARKETING_LEAD ? "Marketing lead" : humanize(stage));
const inAMonth = () => {
  const day = new Date();
  day.setDate(day.getDate() + 30);
  return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
};
const approvedToast = (approved: number, nothing: number) => {
  if (approved) toast.success(`${approved === 1 ? "Approved" : `${approved} approved`}. ${approved === 1 ? "It's" : "They're"} in the Account Backlog as "Prospecting underway": pick the AE and SDR there, and ${approved === 1 ? "it goes" : "they go"} to them when prospecting finishes.`);
  if (nothing) toast.info(`${nothing === 1 ? "One has" : `${nothing} have`} nothing missing, so there's nothing to run. ${nothing === 1 ? "It's" : "They're"} in the Account Backlog to assign.`);
};

function owners(account: OlderAccount): string {
  const named = [account.ae ? `AE ${account.ae}` : null, account.sdr ? `SDR ${account.sdr}` : null].filter(Boolean);
  return named.length ? named.join(", ") : "No rep";
}

function gaps(account: OlderAccount): string {
  const missing = [account.missing_emails ? `${account.missing_emails} no email` : null, account.missing_phones ? `${account.missing_phones} no phone` : null, account.missing_linkedin ? `${account.missing_linkedin} no LinkedIn` : null].filter(Boolean);
  const people = `${account.contacts} ${account.contacts === 1 ? "contact" : "contacts"}`;
  return missing.length ? `${people}: ${missing.join(", ")}` : people;
}

function intentLine(account: OlderAccount): string {
  if (account.intent_score == null && !account.intent_checked_at) return "Not checked yet";
  const score = account.intent_score == null ? "No score" : `Score ${account.intent_score}`;
  return account.intent_checked_at ? `${score}, checked ${formatRelative(account.intent_checked_at)}` : score;
}

function exportRows(rows: OlderAccount[]): string {
  const header = ["Account", "Domain", "AE", "SDR", "Recent date", "Mode", "Contacts", "No email", "No phone", "No LinkedIn", "Last activity", "Deals", "Intent score", "High intent", "Signals", "Status", "Revisit on"];
  const lines = rows.map((row) => [
    row.company, row.domain, row.ae ?? "", row.sdr ?? "", row.recent_date ?? "", row.mode, row.contacts, row.missing_emails, row.missing_phones, row.missing_linkedin, row.last_activity_at ?? "",
    (row.deals ?? []).map((deal) => `${deal.name} (${stageLabel(deal.stage)})`).join("; "), row.intent_score ?? "", row.high_intent ? "Yes" : "No", (row.signals ?? []).join("; "), row.status === "not_now" ? "Not now" : "To review", row.revisit_on ?? "",
  ]); // prettier-ignore
  return toCsv([header, ...lines]);
}

function Row({ account, index, chosen, onChoose, busy, decide, onNotNow, onDrop, onNudge }: { account: OlderAccount; index: number; chosen: boolean; onChoose: (on: boolean) => void; busy: boolean; decide: () => void; onNotNow: () => void; onDrop: () => void; onNudge: () => void }) {
  const deals = account.deals ?? [];
  const signals = account.signals ?? [];
  return (
    <li className="flex gap-3 px-4 py-3 md:px-6" data-tour={`older-row-${index}`}>
      <input type="checkbox" aria-label={`Choose ${account.company}`} className="mt-1 size-3.5 shrink-0 accent-accent" checked={chosen} onChange={(event) => onChoose(event.target.checked)} />
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <Link to={`/accounts/${account.company_id}`} className="break-words font-medium text-fg hover:underline">
            {account.company}
          </Link>
          <span className="break-all text-xs text-fg-muted">{account.domain}</span>
          {account.high_intent ? (
            <Badge tone="warning">
              <Flame aria-hidden className="size-3" /> High intent
            </Badge>
          ) : null}
          {account.note ? <Tag color="amber">{account.note}</Tag> : null}
          <RequalifyTag tag={account.requalify} />
          {account.status === "not_now" ? <Tag>Not now{account.revisit_on ? `, revisit ${formatDay(account.revisit_on)}` : ""}</Tag> : null}
        </div>
        <dl className="grid grid-cols-1 gap-x-4 gap-y-1 text-xs sm:grid-cols-2 lg:grid-cols-3">
          {[
            ["Owner", owners(account)],
            ["Recent date", account.recent_date ? formatDay(account.recent_date) : "No date"],
            ["Contacts", gaps(account)],
            ["Last activity", account.last_activity_at ? formatRelative(account.last_activity_at) : "None"],
            ["Deal history", deals.length ? deals.map((deal) => `${deal.name} (${stageLabel(deal.stage)})`).join(", ") : "No deals"],
            ["Intent", intentLine(account)],
          ].map(([label, value]) => (
            <div key={label} className="flex min-w-0 gap-1.5">
              <dt className="shrink-0 text-fg-muted">{label}</dt>
              <dd className="min-w-0 break-words text-fg">{value}</dd>
            </div>
          ))}
        </dl>
        {account.intent_title || signals.length ? (
          <ul className="flex flex-col gap-0.5 text-xs text-fg">
            {account.intent_title ? <li className="break-words font-medium">{account.intent_title}</li> : null}
            {signals.map((signal) => (
              <li key={signal} className="break-words text-fg-muted">
                {signal}
              </li>
            ))}
          </ul>
        ) : null}
        <div className="flex flex-wrap gap-1">
          <Button size="sm" variant="primary" disabled={busy} onClick={decide} data-tour={`older-approve-${index}`}>
            Approve
          </Button>
          <Button size="sm" variant="ghost" disabled={busy} onClick={onNotNow} data-tour={`older-not-now-${index}`}>
            Not now
          </Button>
          <Button size="sm" variant="ghost" disabled={busy} onClick={onDrop}>
            Drop
          </Button>
          <Button size="sm" variant="ghost" disabled={busy || (!account.ae && !account.sdr)} onClick={onNudge}>
            Nudge
          </Button>
        </div>
      </div>
    </li>
  );
}

/** Annie's "Older accounts to review" (spec 31.18): no live deal and nothing recent, so they wait for her and the reps, high intent first. Only Approve spends anything. */
export function OlderAccounts() {
  const queryClient = useQueryClient();
  const query = useListOlderAccounts({ query: { refetchInterval: 60_000 } });
  const [chosen, setChosen] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [bulk, setBulk] = useState(false);
  const [notNow, setNotNow] = useState<OlderAccount | null>(null);
  const [on, setOn] = useState("");
  const [dropping, setDropping] = useState<OlderAccount | null>(null);
  const [nudging, setNudging] = useState<OlderAccount | null>(null);
  const rows = useMemo(() => query.data?.items ?? [], [query.data]);
  const { visible, bar, clear } = useOlderFilters(rows);

  if (query.isLoading) return <Skeleton className="m-6 h-64" />;
  if (query.error || !query.data) return <ErrorState title="Older accounts didn't load" />;
  // Only what's on screen can be approved, so a filter can't leave a hidden account in the batch.
  const picked = visible.filter((row) => chosen.has(row.company_id));

  const run = async (work: () => Promise<void>, failed: string) => {
    setBusy(true);
    try {
      await work();
      setChosen(new Set());
      setBulk(false);
      setNotNow(null);
      setDropping(null);
      setNudging(null);
      void queryClient.invalidateQueries({ queryKey: getListOlderAccountsQueryKey() });
    } catch (error) {
      reportError(error, failed);
    } finally {
      setBusy(false);
    }
  };
  const approve = (ids: string[]) =>
    run(async () => {
      const result = await approveOlderAccounts({ company_ids: ids });
      approvedToast(result.approved, result.nothing_to_do);
    }, "Couldn't approve that");
  const choose = (id: string, yes: boolean) =>
    setChosen((before) => {
      const after = new Set(before);
      if (yes) after.add(id);
      else after.delete(id);
      return after;
    });

  if (!rows.length) {
    return (
      <div className="p-6">
        <EmptyState icon={History} title="No older accounts to review" description="Accounts with no live deal, assigned before September, come here after eligibility runs." />
      </div>
    );
  }
  return (
    <div className="min-h-0 flex-1 overflow-y-auto">
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-2 md:px-6">
        <p className="min-w-0 flex-1 basis-64 text-xs text-fg-muted">Assigned before September with no live deal, so they aren't in the migration run. Check with the reps. Approve starts normal prospecting and puts it in the Account Backlog, where you pick its AE and SDR; Nudge tells its current owners; Not now and Drop spend nothing.</p>
        <label className="flex items-center gap-1.5 text-xs text-fg">
          <input type="checkbox" className="size-3.5 accent-accent" checked={visible.length > 0 && picked.length === visible.length} onChange={(event) => setChosen(event.target.checked ? new Set(visible.map((row) => row.company_id)) : new Set())} />
          All {visible.length}
        </label>
        <Button size="sm" variant="primary" disabled={busy || !picked.length} onClick={() => setBulk(true)}>
          <CheckCheck aria-hidden className="size-3.5" /> Approve selected{picked.length ? ` (${picked.length})` : ""}
        </Button>
        <Button size="sm" variant="ghost" onClick={() => void downloadCsv(datedFilename("older-accounts"), exportRows(visible))} data-tour="older-export">
          <Download aria-hidden className="size-3.5" /> Export
        </Button>
      </div>
      {bar}
      {!visible.length ? (
        <div className="p-6">
          <EmptyState title="No older accounts match" action={<Button size="sm" onClick={clear}>Clear filters</Button>} />
        </div>
      ) : null}
      <ul className="divide-y divide-line-subtle">
        {visible.map((row, index) => (
          <Row
            key={row.company_id}
            account={row}
            index={index}
            chosen={chosen.has(row.company_id)}
            onChoose={(yes) => choose(row.company_id, yes)}
            busy={busy}
            decide={() => void approve([row.company_id])}
            onNotNow={() => {
              setOn(row.revisit_on ?? inAMonth());
              setNotNow(row);
            }}
            onDrop={() => setDropping(row)}
            onNudge={() => setNudging(row)}
          />
        ))}
      </ul>
      <Dialog
        open={bulk}
        onOpenChange={setBulk}
        title={`Approve ${picked.length} ${picked.length === 1 ? "account" : "accounts"}?`}
        footer={
          <>
            <Button variant="ghost" onClick={() => setBulk(false)}>
              Cancel
            </Button>
            <Button variant="primary" disabled={busy} onClick={() => void approve(picked.map((row) => row.company_id))}>
              Approve
            </Button>
          </>
        }
      >
        <p className="text-sm text-fg">Each goes through normal prospecting, within the credit budgets. There's no other step before it starts.</p>
      </Dialog>
      <Dialog
        open={notNow !== null}
        onOpenChange={(open) => !open && setNotNow(null)}
        title={`Not now: ${notNow?.company ?? ""}`}
        description="It stays here with this date, and nothing is spent on it."
        footer={
          <>
            <Button variant="ghost" onClick={() => setNotNow(null)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              disabled={busy || !on}
              data-tour="older-not-now-save"
              onClick={() =>
                notNow &&
                void run(async () => {
                  await olderAccountNotNow(notNow.company_id, { on });
                  toast.success(`Back on your list ${formatDay(on)}`);
                }, "Couldn't set that")
              }
            >
              Set date
            </Button>
          </>
        }
      >
        <Field label="Revisit on">
          <Input type="date" value={on} onChange={(event) => setOn(event.target.value)} data-tour="older-not-now-date" />
        </Field>
      </Dialog>
      <Dialog
        open={dropping !== null}
        onOpenChange={(open) => !open && setDropping(null)}
        title={`Drop ${dropping?.company ?? ""}?`}
        footer={
          <>
            <Button variant="ghost" onClick={() => setDropping(null)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              disabled={busy}
              onClick={() =>
                dropping &&
                void run(async () => {
                  await dropOlderAccount(dropping.company_id);
                  toast.success("Dropped from the rep's list");
                }, "Couldn't drop that")
              }
            >
              Drop
            </Button>
          </>
        }
      >
        <p className="text-sm text-fg">This is the rep's call. It comes off the list of {dropping ? owners(dropping) : "its rep"}, with the contacts who followed them on it. The account stays in the CRM, and nothing is spent on it.</p>
      </Dialog>
      {nudging ? (
        <NudgeDialog
          account={nudging}
          busy={busy}
          onClose={() => setNudging(null)}
          onNudge={() =>
            void run(async () => {
              const done = await nudgeOlderAccountOwners(nudging.company_id);
              if (done.told.length) toast.success(`${done.told.join(" and ")} ${done.told.length === 1 ? "was" : "were"} nudged.`);
              else toast.info("Nobody new to nudge: they've been told today already, or have left.");
              if (done.left.length) toast.info(`Not told, as they've left: ${done.left.join(" and ")}.`);
            }, "That didn't nudge")
          }
        />
      ) : null}
    </div>
  );
}
