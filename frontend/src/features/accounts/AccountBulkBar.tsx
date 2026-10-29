import { BrainCircuit, CalendarPlus, Download, RefreshCw, UserRoundPlus, X } from "lucide-react";
import { useState } from "react";

import type { AccountOptions, ExportAccountsParams, TeamMember } from "@/shared/api/generated/model";
import { enrichAccounts } from "@/shared/api/generated/prospecting/prospecting";
import { isApiError } from "@/shared/api/http";
import { assignAccounts } from "@/shared/api/legacy";
import { startAccountResearch } from "@/shared/api/generated/accounts/accounts";
import { tagAccounts } from "@/shared/api/legacyAccounts";
import { eachLimited } from "@/shared/lib/eachLimited";
import { formatNumber } from "@/shared/lib/format";
import { Button, Dialog, PersonPicker, Popover, PopoverContent, PopoverTrigger, toast } from "@/shared/ui";
import { EventPicker } from "./EventPicker";
import { downloadAccountsCsv } from "./exportAccounts";
import type { useAccountSelection } from "./useAccountSelection";
import { useRefreshAccounts } from "./useRefreshAccounts";

// Each research searches and reads the web (about $1 of AI), so a bulk run is capped.
const RESEARCH_AT_ONCE = 25;

type Selection = ReturnType<typeof useAccountSelection>;
type Busy = null | "enrich" | "research" | "event" | "ae" | "sdr" | "export";
type Confirm = null | "enrich" | "research";

// Enrichment spends an Apollo credit per account, so more than one asks first.
// Research is free of provider credits but runs Claude for each account, so bigger batches ask too.
const CONFIRM_ENRICH_OVER = 1;
const CONFIRM_RESEARCH_OVER = 10;

function chunks<T>(items: T[], size: number): T[][] {
  return Array.from({ length: Math.ceil(items.length / size) }, (_, index) => items.slice(index * size, index * size + size));
}

interface Props {
  selection: Selection;
  options: AccountOptions | undefined;
  team: TeamMember[] | undefined;
  /** Admins, and the marketing role in Marketing Inbound. */
  canAssign: boolean;
  /** From Marketing Inbound a shared account gets its marketing AE or SDR, and only its marketing prospects follow. */
  origin?: "marketing";
  /** The list's filters and sort, for exporting "all matching". */
  exportParams: ExportAccountsParams;
}

/** Actions on the selected accounts, or on every account matching the filters. */
export function AccountBulkBar({ selection, options, team, canAssign, origin, exportParams }: Props) {
  const refresh = useRefreshAccounts();
  const [busy, setBusy] = useState<Busy>(null);
  const [confirming, setConfirming] = useState<Confirm>(null);
  const [picking, setPicking] = useState<"ae" | "sdr" | "event" | null>(null);
  if (selection.count === 0) return null;

  const run = async (kind: Busy, action: () => Promise<void>) => {
    setBusy(kind);
    try {
      await action();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't go through. Nothing else was changed.");
    } finally {
      setBusy(null);
    }
  };

  const enrich = () =>
    run("enrich", async () => {
      const rows = await selection.resolve();
      let queued = 0;
      let skipped = 0;
      for (const ids of chunks(rows.map((row) => row.id), 100)) {
        const result = await enrichAccounts({ account_ids: ids });
        queued += result.queued;
        skipped += result.skipped;
      }
      toast.success(`Enriching ${formatNumber(queued)} account${queued === 1 ? "" : "s"} in the background`, {
        description: skipped ? `${formatNumber(skipped)} skipped: not yours to edit, or already enriching.` : undefined,
      });
      selection.clear();
      window.setTimeout(() => refresh(), 5000);
    });

  const research = () =>
    run("research", async () => {
      const rows = await selection.resolve();
      if (rows.length > RESEARCH_AT_ONCE) {
        toast.error(`Research up to ${RESEARCH_AT_ONCE} accounts at a time`, { description: "Each one searches and reads the web, about $1 of AI per account." });
        return;
      }
      const { done, failed } = await eachLimited(rows, 4, (row) => startAccountResearch(row.id));
      toast.success(`Researching ${formatNumber(done)} account${done === 1 ? "" : "s"}`, {
        description: `Each takes a minute or two, and every point links to its source.${failed ? ` ${formatNumber(failed)} skipped: not yours to edit.` : ""}`,
      });
      selection.clear();
    });

  const tag = (event: string) =>
    run("event", async () => {
      const rows = await selection.resolve();
      let changed = 0;
      for (const ids of chunks(rows.map((row) => row.id), 200)) changed += (await tagAccounts(event, ids)).companies_changed;
      toast.success(`${event} added to ${formatNumber(changed)} account${changed === 1 ? "" : "s"}`);
      selection.clear();
      refresh();
    });

  const assign = (role: "ae" | "sdr", userId: string | null) =>
    run(role, async () => {
      const rows = await selection.resolve();
      for (const ids of chunks(rows.map((row) => row.id), 200)) await assignAccounts(ids, role, userId, origin);
      toast.success(`${role === "ae" ? "AE" : "SDR"} ${userId ? "set" : "cleared"} on ${formatNumber(rows.length)} accounts`);
      selection.clear();
      refresh();
    });

  const exportRows = () =>
    run("export", async () => {
      const ids = selection.isAll ? [] : (await selection.resolve()).map((row) => row.id);
      await downloadAccountsCsv(exportParams, ids);
    });

  const label = selection.isAll ? `All ${formatNumber(selection.count)}` : formatNumber(selection.count);

  return (
    <div
      role="toolbar"
      aria-label="Bulk actions"
      className="fixed bottom-5 left-1/2 z-[250] flex max-w-[calc(100vw-1.5rem)] -translate-x-1/2 items-center gap-1 overflow-x-auto rounded-xl border border-line bg-surface p-1.5 pl-3 font-ui text-sm text-fg shadow-pop"
    >
      <span className="mr-1.5 font-medium whitespace-nowrap tabular-nums">{label} selected</span>
      <Button size="sm" loading={busy === "research"} onClick={() => (selection.count > CONFIRM_RESEARCH_OVER ? setConfirming("research") : void research())}>
        <BrainCircuit /> Research
      </Button>
      <Button size="sm" loading={busy === "enrich"} onClick={() => (selection.count > CONFIRM_ENRICH_OVER ? setConfirming("enrich") : void enrich())}>
        <RefreshCw /> Enrich
      </Button>
      <Popover open={picking === "event"} onOpenChange={(open) => setPicking(open ? "event" : null)}>
        <PopoverTrigger asChild>
          <Button size="sm" loading={busy === "event"}>
            <CalendarPlus /> Event
          </Button>
        </PopoverTrigger>
        <PopoverContent side="top" className="w-64">
          <EventPicker
            events={options?.events ?? []}
            onPick={(event) => {
              setPicking(null);
              void tag(event);
            }}
          />
        </PopoverContent>
      </Popover>
      {canAssign
        ? (["ae", "sdr"] as const).map((role) => (
            <Popover key={role} open={picking === role} onOpenChange={(open) => setPicking(open ? role : null)}>
              <PopoverTrigger asChild>
                <Button size="sm" loading={busy === role}>
                  <UserRoundPlus /> {role === "ae" ? "Assign AE" : "Assign SDR"}
                </Button>
              </PopoverTrigger>
              <PopoverContent side="top" className="w-60">
                <PersonPicker
                  people={team}
                  preferRole={role}
                  onPick={(userId) => {
                    setPicking(null);
                    void assign(role, userId);
                  }}
                />
              </PopoverContent>
            </Popover>
          ))
        : null}
      <Button size="sm" loading={busy === "export"} onClick={() => void exportRows()}>
        <Download /> Export
      </Button>
      <Button size="icon" variant="ghost" aria-label="Clear selection" onClick={selection.clear}>
        <X />
      </Button>

      <Dialog
        open={confirming !== null}
        onOpenChange={(open) => !open && setConfirming(null)}
        title={confirming === "research" ? `Research ${label.toLowerCase()} accounts?` : `Enrich ${label.toLowerCase()} accounts?`}
        description={
          confirming === "research"
            ? "Claude reads the web and each account's own prospects, then writes its brief, buying signals and ICP score. No Apollo or Hunter credits."
            : `Each account looked up uses an Apollo credit: up to ${formatNumber(selection.count)} credits. Accounts you can't edit, or that are already enriching, are skipped. Manual edits are never overwritten.`
        }
        footer={
          <>
            <Button onClick={() => setConfirming(null)}>Cancel</Button>
            <Button
              variant="primary"
              onClick={() => {
                const kind = confirming;
                setConfirming(null);
                void (kind === "research" ? research() : enrich());
              }}
            >
              {confirming === "research" ? "Research" : "Enrich"} {formatNumber(selection.count)}
            </Button>
          </>
        }
      >
        <p className="text-sm text-fg-muted">They run in the background; the list updates as they finish.</p>
      </Dialog>
    </div>
  );
}
