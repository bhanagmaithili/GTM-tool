import { useEffect, useMemo, useState } from "react";

import { StageAcvFields } from "@/features/plan/StageAcvFields";
import { acvRecorder, checkAcv, startingAcv, type AcvDraft } from "@/features/plan/stageAcv";
import type { DealOptions } from "@/shared/api/generated/model";
import { useGetDeal } from "@/shared/api/generated/deals/deals";
import { hasFlag, labelOf } from "@/shared/lib/picklists";
import { useMe } from "@/shared/session/me";
import { useVoiceNote } from "@/features/sourcing/useVoiceNote";
import { Button, Dialog, Field, Input, MultiSelect, Segmented, Skeleton, Textarea } from "@/shared/ui";
import { closeFields, closeProblem, freshClose, stageAsks, type CloseDraft } from "./stageClose";
import { StageCloseFields } from "./StageCloseFields";
import { useMoveDeal, type GateNote } from "./useMoveDeal";

export interface PendingMove {
  deal: { id: string; name: string; stage: string; account: { id: string } | null; use_case: string[] };
  to: string;
}

interface Props {
  move: PendingMove | null;
  options: DealOptions | undefined;
  onClose: () => void;
}

/** What the rep picked, plus anything someone else added since the board loaded. */
function mergeUseCases(picked: string[], current: string[], prefilled: string[]): string[] {
  const seen = new Set(prefilled);
  return [...new Set([...picked, ...current.filter((option) => !seen.has(option))])];
}

const gateKeys = (options: DealOptions | undefined, stage: string) =>
  (options?.meddpicc_dimensions ?? []).map((d) => d.value).filter((key) => hasFlag(options?.stage_rules, stage, `gate_${key}`));

/**
 * Confirm a stage move, asking only what the target stage needs (per the
 * workspace's stage rules): a close reason, MEDDPICC evidence, use cases, a value, the first-year ACV.
 */
export function StageMoveDialog({ move, options, onClose }: Props) {
  const to = move?.to ?? "";
  const label = (id: string) => options?.stages.find((stage) => stage.id === id)?.label ?? id;
  const asks = stageAsks(options, to);
  const needsUseCase = hasFlag(options?.stage_rules, to, "requires_use_case");
  const needsAcv = hasFlag(options?.stage_rules, to, "requires_first_year_acv");
  // The ACV step asks for the value itself when the deal has none, so the value rule only asks on its own.
  const valueRule = hasFlag(options?.stage_rules, to, "requires_value") && !needsAcv;
  const gates = useMemo(() => gateKeys(options, to), [options, to]);
  // Demo done is the first time there's a fair number to give: asked, not insisted on.
  const offersValue = to === "demo_done" && !valueRule && !needsAcv;
  const detail = useGetDeal(move?.deal.id ?? "", { query: { enabled: Boolean(move && (gates.length || needsAcv || valueRule || offersValue)) } });
  const noValueYet = Boolean(detail.data) && !(Number(detail.data?.value) > 0);
  const needsValue = valueRule && noValueYet;
  const asksValue = offersValue && noValueYet;
  const { data: me } = useMe();
  const [close, setClose] = useState<CloseDraft>(() => freshClose(to));
  const [useCases, setUseCases] = useState<string[]>([]);
  const [notes, setNotes] = useState<Record<string, GateNote>>({});
  const [acv, setAcv] = useState<AcvDraft>({ acv: "", value: "" });
  const [value, setValue] = useState("");
  const voice = useVoiceNote();
  const save = useMoveDeal();

  useEffect(() => {
    setClose(freshClose(move?.to ?? "", new Date(), stageAsks(options, move?.to ?? "")));
    setValue("");
    setUseCases(move?.deal.use_case ?? []);
    voice.clear();
    // Starting again for each move; the options don't change under it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [move]);
  useEffect(() => {
    const dims = new Map((detail.data?.meddpicc.dimensions ?? []).map((d) => [d.key, d]));
    setNotes(Object.fromEntries(gates.map((key) => [key, { key, current: dims.get(key)?.level ?? 0, level: Math.max(1, dims.get(key)?.level ?? 1), notes: dims.get(key)?.notes ?? "" }])));
  }, [detail.data, gates]);
  useEffect(() => {
    if (detail.data) setAcv(startingAcv(detail.data));
  }, [detail.data, move]);

  if (!move) return null;
  const acvCheck = needsAcv && detail.data ? checkAcv(detail.data, acvRecorder(me, detail.data), acv) : null;
  const amount = Number(value.replace(/[^0-9.]/g, ""));
  const blocked =
    voice.recording || closeProblem(asks, close, new Date(), Boolean(voice.note)) !== null || (needsUseCase && useCases.length === 0) || (needsAcv && !acvCheck?.ready) || (valueRule && detail.isLoading) || (needsValue && !(amount > 0));
  const confirm = () =>
    save.mutate(
      {
        dealId: move.deal.id,
        dealName: move.deal.name,
        accountId: move.deal.account?.id ?? null,
        to,
        toLabel: label(to),
        ...closeFields(asks, close),
        audio: asks.needsNote ? voice.note : null,
        notes: Object.values(notes),
        useCases: needsUseCase ? mergeUseCases(useCases, detail.data?.use_case ?? move.deal.use_case, move.deal.use_case) : undefined,
        credit: acvCheck?.write ?? undefined,
        value: needsValue || (asksValue && amount > 0) ? amount : undefined,
      },
      { onSuccess: onClose },
    );

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !save.isPending && onClose()}
      title="Move this deal?"
      description={`${move.deal.name}: ${label(move.deal.stage)} → ${label(to)}`}
      footer={
        <>
          <Button onClick={onClose} disabled={save.isPending}>
            Cancel
          </Button>
          <Button variant="primary" data-tour="stage-move-confirm" loading={save.isPending} disabled={blocked} onClick={confirm}>
            Yes, move it
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <StageCloseFields asks={asks} draft={close} options={options} voice={voice} onChange={(changes) => setClose((current) => ({ ...current, ...changes }))} />
        {needsAcv ? (
          detail.isLoading ? (
            <Skeleton className="h-16" />
          ) : detail.data && acvCheck ? (
            <StageAcvFields deal={detail.data} draft={acv} check={acvCheck} onChange={setAcv} />
          ) : (
            <p className="text-sm text-danger">The deal&apos;s value didn&apos;t load, and this stage needs its first-year ACV. Close this and try again.</p>
          )
        ) : null}
        {needsValue ? (
          <Field label={`Deal value (${detail.data?.currency ?? "USD"})`} hint="This stage needs a value, so the pipeline and the forecast have a number. A fair estimate is fine.">
            <Input inputMode="decimal" autoFocus value={value} placeholder="e.g. 150000" onChange={(event) => setValue(event.target.value)} />
          </Field>
        ) : null}
        {asksValue ? (
          <Field label={`Deal value (${detail.data?.currency ?? "USD"}), optional`} hint="A fair estimate now gives the pipeline and the forecast a number. You can change it later.">
            <Input inputMode="decimal" value={value} placeholder="e.g. 150000" onChange={(event) => setValue(event.target.value)} />
          </Field>
        ) : null}
        {needsUseCase ? (
          <div className="flex flex-col gap-1.5">
            <span className="text-sm font-medium text-fg">Use cases (at least one)</span>
            <MultiSelect label="Use cases" options={(options?.use_cases ?? []).map((o) => ({ value: o.value, label: o.label }))} value={useCases} onChange={setUseCases} />
            <span className="text-xs text-fg-muted">Also added to the account.</span>
          </div>
        ) : null}
        {gates.length ? (
          detail.isLoading ? (
            <Skeleton className="h-32" />
          ) : (
            <div className="flex flex-col gap-3">
              <p className="text-sm text-fg-muted">What do we know for this stage? Optional, but it moves the forecast: levels only go up.</p>
              {gates.map((key) => {
                const note = notes[key];
                if (!note) return null;
                const hint = options?.meddpicc_dimensions.find((d) => d.value === key)?.hint ?? undefined;
                return (
                  <div key={key} className="flex flex-col gap-1.5 rounded-lg border border-line p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-sm font-medium text-fg">{labelOf(options?.meddpicc_dimensions, key)}</span>
                      <Segmented
                        label={`${labelOf(options?.meddpicc_dimensions, key)} level`}
                        options={(options?.meddpicc_levels ?? []).filter((o) => o.value !== "0").map((o) => ({ value: o.value, label: o.label }))}
                        value={String(note.level)}
                        onChange={(value) => setNotes({ ...notes, [key]: { ...note, level: Number(value) } })}
                      />
                    </div>
                    <Textarea aria-label={`${labelOf(options?.meddpicc_dimensions, key)} evidence`} placeholder={hint} value={note.notes} onChange={(event) => setNotes({ ...notes, [key]: { ...note, notes: event.target.value } })} />
                  </div>
                );
              })}
            </div>
          )
        ) : null}
        {!asks.needsNote && !asks.asksReason && !asks.asksRevisit && !asks.asksDoNotTarget && !needsUseCase && !needsAcv && !needsValue && !asksValue && !gates.length ? <p className="text-sm text-fg-muted">The move is logged in the deal's history and timeline.</p> : null}
      </div>
    </Dialog>
  );
}
