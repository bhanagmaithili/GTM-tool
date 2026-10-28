import { Download, Hand, RefreshCw, UserRoundPlus, X } from "lucide-react";
import { useState } from "react";

import type { MeRead, ProspectListItem, ProspectOptions, TeamMember } from "@/shared/api/generated/model";
import { enrichProspects } from "@/shared/api/generated/prospecting/prospecting";
import { isApiError } from "@/shared/api/http";
import { assignProspects } from "@/shared/api/legacy";
import { datedFilename, downloadCsv } from "@/shared/lib/csv";
import { formatNumber } from "@/shared/lib/format";
import type { Selection } from "@/shared/lib/useRowSelection";
import { adminHere } from "@/shared/session/marketing";
import { Button, Dialog, PersonPicker, Popover, PopoverContent, PopoverTrigger, toast } from "@/shared/ui";
import { prospectsCsv } from "./exportCsv";
import { ProspectBulkMore } from "./ProspectBulkMore";
import { useRefreshProspects } from "./useRefreshProspects";

type Busy = null | "enrich" | "ae" | "sdr" | "claim" | "export";

// Bigger selections ask first: every enrichment spends provider credits.
const CONFIRM_ENRICH_OVER = 25;

function chunks<T>(items: T[], size: number): T[][] {
  return Array.from({ length: Math.ceil(items.length / size) }, (_, index) => items.slice(index * size, index * size + size));
}

const plural = (count: number, word: string) => `${formatNumber(count)} ${word}${count === 1 ? "" : "s"}`;

interface Props {
  selection: Selection<ProspectListItem>;
  options: ProspectOptions | undefined;
  team: TeamMember[] | undefined;
  me: MeRead | undefined;
  /** The Marketing Inbound list, where the marketing role assigns and deletes its leads as an admin would. */
  marketing?: boolean;
}

/** Actions on the selected prospects, or on every prospect matching the filters. */
export function ProspectBulkBar({ selection, options, team, me, marketing = false }: Props) {
  const refresh = useRefreshProspects();
  const [busy, setBusy] = useState<Busy>(null);
  const [confirming, setConfirming] = useState(false);
  const [picking, setPicking] = useState<"ae" | "sdr" | null>(null);
  if (selection.count === 0) return null;

  const isAdmin = Boolean(me?.is_admin && !me.impersonated_by);
  // The server skips prospects the marketing role may not edit (those without the marketing mark).
  const assigns = adminHere(me, marketing);
  // Reps claim open slots for themselves; only admins hand prospects to others.
  const claimRole = !isAdmin && !me?.impersonated_by && (me?.role === "sdr" || me?.role === "ae") ? me.role : null;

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
        const result = await enrichProspects({ prospect_ids: ids });
        queued += result.queued;
        skipped += result.skipped;
      }
      toast.success(`Enriching ${plural(queued, "prospect")} in the background`, {
        description: skipped ? `${formatNumber(skipped)} skipped: not yours to edit, or already enriching.` : "Manual edits are never overwritten.",
      });
      selection.clear();
      window.setTimeout(() => refresh(), 5000);
    });

  const assign = (role: "ae" | "sdr", userId: string | null, kind: Busy = role) =>
    run(kind, async () => {
      const rows = await selection.resolve();
      let updated = 0;
      let skipped = 0;
      for (const ids of chunks(rows.map((row) => row.id), 200)) {
        const result = await assignProspects(ids, role, userId);
        updated += result.updated;
        skipped += result.skipped;
      }
      const slot = role === "ae" ? "AE" : "SDR";
      toast.success(kind === "claim" ? `You're now the ${slot} on ${plural(updated, "prospect")}` : `${slot} ${userId ? "set" : "cleared"} on ${plural(updated, "prospect")}`, {
        description: skipped ? `${formatNumber(skipped)} skipped: ${kind === "claim" ? "someone else already holds the slot" : "you can't edit them"}.` : undefined,
      });
      selection.clear();
      refresh();
    });

  const exportRows = () =>
    run("export", async () => {
      const rows = await selection.resolve();
      downloadCsv(datedFilename("prospects-selected"), prospectsCsv(rows, options));
    });

  const label = selection.isAll ? `All ${formatNumber(selection.count)}` : formatNumber(selection.count);

  return (
    <div
      role="toolbar"
      aria-label="Bulk actions"
      className="fixed bottom-5 left-1/2 z-[250] flex max-w-[calc(100vw-1.5rem)] -translate-x-1/2 items-center gap-1 overflow-x-auto rounded-xl border border-line bg-surface p-1.5 pl-3 font-ui text-sm text-fg shadow-pop"
    >
      <span className="mr-1.5 font-medium whitespace-nowrap tabular-nums">{label} selected</span>
      <Button size="sm" loading={busy === "enrich"} onClick={() => (selection.count > CONFIRM_ENRICH_OVER ? setConfirming(true) : void enrich())}>
        <RefreshCw /> Enrich
      </Button>
      {claimRole ? (
        <Button size="sm" loading={busy === "claim"} onClick={() => void assign(claimRole, me?.id ?? null, "claim")}>
          <Hand /> Claim as {claimRole.toUpperCase()}
        </Button>
      ) : null}
      {assigns
        ? (["sdr", "ae"] as const).map((role) => (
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
      <ProspectBulkMore selection={selection} options={options} me={me} marketing={marketing} />
      <Button size="icon" variant="ghost" aria-label="Clear selection" onClick={selection.clear}>
        <X />
      </Button>

      <Dialog
        open={confirming}
        onOpenChange={setConfirming}
        title={`Enrich ${label.toLowerCase()} prospects?`}
        description="Each lookup uses data-provider credits. Prospects you can't edit, or that are already enriching, are skipped. Manual edits are never overwritten."
        footer={
          <>
            <Button onClick={() => setConfirming(false)}>Cancel</Button>
            <Button
              variant="primary"
              onClick={() => {
                setConfirming(false);
                void enrich();
              }}
            >
              Enrich {formatNumber(selection.count)}
            </Button>
          </>
        }
      >
        <p className="text-sm text-fg-muted">They run one after another in the background; the list updates as they finish.</p>
      </Dialog>
    </div>
  );
}
