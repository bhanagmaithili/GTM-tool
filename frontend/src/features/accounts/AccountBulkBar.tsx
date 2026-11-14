import { useQuery } from "@tanstack/react-query";
import { Ban, CalendarPlus, Download, ListPlus, Pause, UserRoundPlus, X } from "lucide-react";
import { useState } from "react";

import { getCampaignPeople } from "@/shared/api/generated/accounts/accounts";
import type { AccountOptions, ExportAccountsParams, TeamMember } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { assignAccounts } from "@/shared/api/legacy";
import { tagAccounts } from "@/shared/api/legacyAccounts";
import { formatNumber } from "@/shared/lib/format";
import { Button, PersonPicker, Popover, PopoverContent, PopoverTrigger, toast } from "@/shared/ui";
import { useMe } from "@/shared/session/me";
import { EventPicker } from "./EventPicker";
import { PauseCampaignDialog } from "@/features/outreach/PauseDialogs";
import { canMarkNotAFit, NotAFitDialog } from "./NotAFitDialog";
import { TagPicker } from "@/features/tags/TagPicker";
import { AccountsEnrollDialog } from "./AccountsEnrollDialog";
import { RepNotAFitDialog } from "./RepNotAFitDialog";
import { downloadAccountsCsv } from "./exportAccounts";
import type { useAccountSelection } from "./useAccountSelection";
import { useRefreshAccounts } from "./useRefreshAccounts";

type Selection = ReturnType<typeof useAccountSelection>;
type Busy = null | "event" | "ae" | "sdr" | "export" | "enroll" | "pause";
const MAX_ACCOUNTS = 5000;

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
  const [picking, setPicking] = useState<"ae" | "sdr" | "event" | null>(null);
  const [notAFit, setNotAFit] = useState<string[] | null>(null);
  const [repNotAFit, setRepNotAFit] = useState<string[] | null>(null);
  const [campaigns, setCampaigns] = useState<{ kind: "pause"; ids: string[] } | null>(null);
  const [enrolling, setEnrolling] = useState<string[] | null>(null);
  const { data: me } = useMe();
  // What Pause would stop: looked up for a hand-picked few. For "all matching" it is checked when the button is pressed.
  const picked = selection.isAll ? [] : [...selection.tableSelection.selected];
  const running = useQuery({
    queryKey: ["accounts-running", picked.sort().join(",")],
    queryFn: () => getCampaignPeople({ account_ids: picked }),
    enabled: picked.length > 0 && picked.length <= 200,
    staleTime: 30_000,
  });
  const nothingRunning = running.data?.running === 0;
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
      {me?.view_only ? null : <TagPicker bulk targets={async () => ({ account_ids: (await selection.resolve()).map((row) => row.id).slice(0, 5000) })} />}
      {me?.view_only ? null : (
        <Button
          size="sm"
          loading={busy === "enroll"}
          disabled={selection.isAll && selection.count > MAX_ACCOUNTS}
          title={selection.isAll && selection.count > MAX_ACCOUNTS ? `Pick up to ${formatNumber(MAX_ACCOUNTS)} accounts` : undefined}
          onClick={() => void run("enroll", async () => setEnrolling((await selection.resolve()).map((row) => row.id).slice(0, MAX_ACCOUNTS)))}
        >
          <ListPlus /> Add to sequence
        </Button>
      )}
      {nothingRunning ? null : (
        <Button
          size="sm"
          loading={busy === "pause"}
          disabled={selection.isAll && selection.count > 200}
          title={selection.isAll && selection.count > 200 ? "Pick up to 200 accounts" : undefined}
          onClick={() =>
            void run("pause", async () => {
              const ids = (await selection.resolve()).map((row) => row.id).slice(0, 200);
              if (selection.isAll && (await getCampaignPeople({ account_ids: ids })).running === 0) return void toast.message("Nothing is running in these accounts, so there is nothing to pause.");
              setCampaigns({ kind: "pause", ids });
            })
          }
        >
          <Pause /> Pause campaigns
        </Button>
      )}
      {enrolling ? (
        <AccountsEnrollDialog
          accountIds={enrolling}
          onlyFree={exportParams.outreach === "people_free"}
          designation={{ titles: exportParams.designation ?? [], contains: exportParams.designation_contains ?? "" }}
          onClose={() => setEnrolling(null)}
          onDone={() => {
            selection.clear();
            refresh();
          }}
        />
      ) : null}
      {campaigns?.kind === "pause" ? (
        <PauseCampaignDialog
          target={{ companyIds: campaigns.ids, name: `${formatNumber(campaigns.ids.length)} account${campaigns.ids.length === 1 ? "" : "s"}` }}
          onClose={() => setCampaigns(null)}
          onDone={() => {
            setCampaigns(null);
            selection.clear();
            refresh();
          }}
        />
      ) : null}
      {me && !me.impersonated_by && !canMarkNotAFit(me) ? (
        <Button size="sm" onClick={() => void run(null, async () => setRepNotAFit((await selection.resolve()).map((row) => row.id).slice(0, 200)))}>
          <Ban /> Mark not fit
        </Button>
      ) : null}
      {repNotAFit ? (
        <RepNotAFitDialog
          accounts={repNotAFit}
          onClose={() => setRepNotAFit(null)}
          onDone={() => {
            selection.clear();
            refresh();
          }}
        />
      ) : null}
      {canMarkNotAFit(me) ? (
        <Button size="sm" onClick={() => void run(null, async () => setNotAFit((await selection.resolve()).map((row) => row.id).slice(0, 200)))}>
          <Ban /> Not a fit
        </Button>
      ) : null}
      {notAFit ? (
      <NotAFitDialog
        open
        accountIds={notAFit ?? []}
        onClose={() => setNotAFit(null)}
        onDone={() => {
          selection.clear();
          refresh();
        }}
      />
      ) : null}
      <Button size="icon" variant="ghost" aria-label="Clear selection" onClick={selection.clear}>
        <X />
      </Button>
    </div>
  );
}
