import { ArrowRightLeft, Download, Tag as TagIcon, UserRoundPlus, X } from "lucide-react";
import { useState } from "react";

import type { DealCard, DealOptions, TeamMember } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { updateDeals, type BulkDealChange } from "@/shared/api/legacy";
import { datedFilename, downloadCsv } from "@/shared/lib/csv";
import { formatNumber } from "@/shared/lib/format";
import { hasFlag } from "@/shared/lib/picklists";
import { Button, Dialog, Field, Input, Menu, MenuContent, MenuItem, MenuLabel, MenuTrigger, PersonPicker, Popover, PopoverContent, PopoverTrigger, Select, Textarea, toast } from "@/shared/ui";
import { dealsCsv } from "./exportCsv";
import { useRefreshDeals } from "./useRefreshDeals";

const BATCH = 200;

interface Props {
  selected: DealCard[];
  options: DealOptions | undefined;
  team: TeamMember[] | undefined;
  onClear: () => void;
}

/** Changes to every selected deal at once. Moves skip the MEDDPICC and use-case gates, as on the classic board; a stage that needs each deal's first-year ACV is one move at a time. */
export function DealBulkBar({ selected, options, team, onClear }: Props) {
  const refresh = useRefreshDeals();
  const [busy, setBusy] = useState(false);
  const [closing, setClosing] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [detail, setDetail] = useState("");
  const [tag, setTag] = useState("");
  const [picking, setPicking] = useState(false);
  if (selected.length === 0) return null;

  const run = async (change: Omit<BulkDealChange, "deal_ids">, done: string) => {
    setBusy(true);
    try {
      const ids = selected.map((deal) => deal.id);
      for (let start = 0; start < ids.length; start += BATCH) await updateDeals({ ...change, deal_ids: ids.slice(start, start + BATCH) });
      toast.success(done);
      onClear();
      refresh();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't go through", { description: "Nothing was changed for that batch." });
    } finally {
      setBusy(false);
    }
  };

  const label = (id: string) => options?.stages.find((stage) => stage.id === id)?.label ?? id;
  const count = `${formatNumber(selected.length)} deal${selected.length === 1 ? "" : "s"}`;
  const move = (stage: string) => {
    // The first-year ACV is each deal's own number (what its AE is measured on), so there's no one answer for many.
    if (hasFlag(options?.stage_rules, stage, "requires_first_year_acv")) {
      toast.error(`${label(stage)} needs each deal's first-year ACV`, { description: "Move these deals one at a time from the board or each deal's page." });
      return;
    }
    const unvalued = selected.filter((deal) => !(Number(deal.value) > 0)).length;
    if (hasFlag(options?.stage_rules, stage, "requires_value") && unvalued) {
      toast.error(`${label(stage)} needs a value on each deal`, { description: `${formatNumber(unvalued)} of these have none. Add them, or move those deals one at a time.` });
      return;
    }
    const asks = hasFlag(options?.stage_rules, stage, "requires_close_reason") || hasFlag(options?.stage_rules, stage, "asks_close_reason");
    if (asks) {
      setReason("");
      setDetail("");
      setClosing(stage);
    } else void run({ stage }, `Moved ${count} to ${label(stage)}`);
  };
  const needsReason = closing ? hasFlag(options?.stage_rules, closing, "requires_close_reason") : false;

  return (
    <div
      role="toolbar"
      aria-label="Bulk actions"
      className="fixed bottom-5 left-1/2 z-[250] flex max-w-[calc(100vw-1.5rem)] -translate-x-1/2 items-center gap-1 overflow-x-auto rounded-xl border border-line bg-surface p-1.5 pl-3 font-ui text-sm text-fg shadow-pop"
    >
      <span className="mr-1.5 font-medium whitespace-nowrap tabular-nums">{count} selected</span>
      <Menu>
        <MenuTrigger asChild>
          <Button size="sm" loading={busy}>
            <ArrowRightLeft /> Move to
          </Button>
        </MenuTrigger>
        <MenuContent side="top" className="max-h-80 overflow-y-auto">
          <MenuLabel>Move to stage</MenuLabel>
          {options?.stages.map((stage) => (
            <MenuItem key={stage.id} onSelect={() => move(stage.id)}>
              {stage.label}
            </MenuItem>
          ))}
        </MenuContent>
      </Menu>
      <Popover open={picking} onOpenChange={setPicking}>
        <PopoverTrigger asChild>
          <Button size="sm" disabled={busy}>
            <UserRoundPlus /> Reassign AE
          </Button>
        </PopoverTrigger>
        <PopoverContent side="top" className="w-60">
          <PersonPicker
            people={team}
            preferRole="ae"
            onPick={(userId) => {
              setPicking(false);
              const name = team?.find((member) => member.id === userId)?.name;
              void run({ reassign: true, assigned_to_id: userId }, userId ? `${name ?? "The new AE"} now owns ${count}` : `AE cleared on ${count}`);
            }}
          />
        </PopoverContent>
      </Popover>
      <Popover>
        <PopoverTrigger asChild>
          <Button size="sm" disabled={busy}>
            <TagIcon /> Add tag
          </Button>
        </PopoverTrigger>
        <PopoverContent side="top" className="w-60 p-2">
          <form
            className="flex gap-1.5"
            onSubmit={(event) => {
              event.preventDefault();
              const value = tag.trim();
              if (!value) return;
              setTag("");
              void run({ add_tags: [value] }, `Tagged ${count} "${value}"`);
            }}
          >
            <Input autoFocus value={tag} onChange={(event) => setTag(event.target.value)} placeholder="Tag" aria-label="Tag" />
            <Button type="submit" size="sm" variant="primary" disabled={!tag.trim()}>
              Add
            </Button>
          </form>
        </PopoverContent>
      </Popover>
      <Button size="sm" onClick={() => downloadCsv(datedFilename("pipeline-deals-selected"), dealsCsv(selected, options))}>
        <Download /> Export
      </Button>
      <Button size="icon" variant="ghost" aria-label="Clear selection" onClick={onClear}>
        <X />
      </Button>

      <Dialog
        open={closing !== null}
        onOpenChange={(open) => !open && setClosing(null)}
        title={`Close ${count}?`}
        description={closing ? `Moves them to ${label(closing)}, with one reason for all.` : undefined}
        footer={
          <>
            <Button onClick={() => setClosing(null)}>Cancel</Button>
            <Button
              variant="primary"
              disabled={needsReason && !reason}
              onClick={() => {
                const stage = closing ?? "";
                setClosing(null);
                void run({ stage, reason: reason || null, reason_detail: detail.trim() || null }, `Moved ${count} to ${label(stage)}`);
              }}
            >
              Close {count}
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3">
          <Field label={needsReason ? "Close reason" : "Close reason (optional)"}>
            <Select value={reason} onChange={(event) => setReason(event.target.value)}>
              <option value="">{needsReason ? "Pick a reason" : "No reason"}</option>
              {options?.close_reasons.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Detail" hint="Powers the win/loss rollup.">
            <Textarea value={detail} onChange={(event) => setDetail(event.target.value)} />
          </Field>
        </div>
      </Dialog>
    </div>
  );
}
