import { ArrowRightLeft, Download, Tag as TagIcon, UserRoundPlus, X } from "lucide-react";
import { useState } from "react";

import type { DealCard, DealOptions, TeamMember } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { updateDeals, uploadStageNoteAudio, type BulkDealChange } from "@/shared/api/legacy";
import { useVoiceNote } from "@/features/sourcing/useVoiceNote";
import { datedFilename, downloadCsv } from "@/shared/lib/csv";
import { formatNumber } from "@/shared/lib/format";
import { hasFlag } from "@/shared/lib/picklists";
import { Button, Dialog, Input, Menu, MenuContent, MenuItem, MenuLabel, MenuTrigger, PersonPicker, Popover, PopoverContent, PopoverTrigger, toast } from "@/shared/ui";
import { dealsCsv } from "./exportCsv";
import { closeFields, closeProblem, freshClose, stageAsks, type CloseDraft } from "./stageClose";
import { StageCloseFields } from "./StageCloseFields";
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
  const [close, setClose] = useState<CloseDraft>(() => freshClose(""));
  const voice = useVoiceNote();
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
    const asks = stageAsks(options, stage);
    if (asks.asksReason || asks.asksRevisit || asks.asksDoNotTarget) {
      setClose(freshClose(stage, new Date(), asks));
      voice.clear();
      setClosing(stage);
    } else void run({ stage }, `Moved ${count} to ${label(stage)}`);
  };
  const closingAsks = stageAsks(options, closing ?? "");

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
              disabled={voice.recording || closeProblem(closingAsks, close, new Date(), Boolean(voice.note)) !== null}
              onClick={async () => {
                const stage = closing ?? "";
                const fields = closeFields(closingAsks, close);
                const audioId = fields.stageNote && voice.note ? (await uploadStageNoteAudio(voice.note)).audio_id : undefined;
                const stageNote = fields.stageNote ? { ...fields.stageNote, ...(audioId ? { audio_id: audioId } : {}) } : null;
                setClosing(null);
                void run(
                  { stage, stage_note: stageNote, reason: fields.reason, reason_detail: fields.reasonDetail, do_not_target: fields.doNotTarget, do_not_target_reason: fields.doNotTargetReason, revisit_date: fields.revisitDate },
                  `Moved ${count} to ${label(stage)}`,
                );
              }}
            >
              Close {count}
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3">
          <StageCloseFields asks={closingAsks} draft={close} options={options} voice={voice} onChange={(changes) => setClose((current) => ({ ...current, ...changes }))} />
        </div>
      </Dialog>
    </div>
  );
}
