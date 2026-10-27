import { Download, RefreshCw, UserRoundPlus, X } from "lucide-react";
import { useState } from "react";

import type { AccountOptions, TeamMember } from "@/shared/api/generated/model";
import { enrichAccounts } from "@/shared/api/generated/prospecting/prospecting";
import { isApiError } from "@/shared/api/http";
import { assignAccounts } from "@/shared/api/legacy";
import { datedFilename, downloadCsv } from "@/shared/lib/csv";
import { formatNumber } from "@/shared/lib/format";
import { Button, Dialog, PersonPicker, Popover, PopoverContent, PopoverTrigger, toast } from "@/shared/ui";
import { accountsCsv } from "./exportCsv";
import type { useAccountSelection } from "./useAccountSelection";
import { useRefreshAccounts } from "./useRefreshAccounts";

type Selection = ReturnType<typeof useAccountSelection>;
type Busy = null | "enrich" | "ae" | "sdr" | "export";

// Bigger selections ask first: every enrichment spends provider credits.
const CONFIRM_ENRICH_OVER = 25;

function chunks<T>(items: T[], size: number): T[][] {
  return Array.from({ length: Math.ceil(items.length / size) }, (_, index) => items.slice(index * size, index * size + size));
}

interface Props {
  selection: Selection;
  options: AccountOptions | undefined;
  team: TeamMember[] | undefined;
  isAdmin: boolean;
}

/** Actions on the selected accounts, or on every account matching the filters. */
export function AccountBulkBar({ selection, options, team, isAdmin }: Props) {
  const refresh = useRefreshAccounts();
  const [busy, setBusy] = useState<Busy>(null);
  const [confirming, setConfirming] = useState(false);
  const [picking, setPicking] = useState<"ae" | "sdr" | null>(null);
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

  const assign = (role: "ae" | "sdr", userId: string | null) =>
    run(role, async () => {
      const rows = await selection.resolve();
      for (const ids of chunks(rows.map((row) => row.id), 200)) await assignAccounts(ids, role, userId);
      toast.success(`${role === "ae" ? "AE" : "SDR"} ${userId ? "set" : "cleared"} on ${formatNumber(rows.length)} accounts`);
      selection.clear();
      refresh();
    });

  const exportRows = () =>
    run("export", async () => {
      const rows = await selection.resolve();
      downloadCsv(datedFilename("accounts"), accountsCsv(rows, options));
    });

  const label = selection.isAll ? `All ${formatNumber(selection.count)}` : formatNumber(selection.count);

  return (
    <div
      data-ui=""
      role="toolbar"
      aria-label="Bulk actions"
      className="fixed bottom-5 left-1/2 z-[250] flex max-w-[calc(100vw-1.5rem)] -translate-x-1/2 items-center gap-1 overflow-x-auto rounded-xl border border-line bg-surface p-1.5 pl-3 font-ui text-sm text-fg shadow-pop"
    >
      <span className="mr-1.5 font-medium whitespace-nowrap tabular-nums">{label} selected</span>
      <Button size="sm" loading={busy === "enrich"} onClick={() => (selection.count > CONFIRM_ENRICH_OVER ? setConfirming(true) : void enrich())}>
        <RefreshCw /> Enrich
      </Button>
      {isAdmin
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
        open={confirming}
        onOpenChange={setConfirming}
        title={`Enrich ${label.toLowerCase()} accounts?`}
        description="Each lookup uses data-provider credits. Accounts you can't edit, or that are already enriching, are skipped. Manual edits are never overwritten."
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
