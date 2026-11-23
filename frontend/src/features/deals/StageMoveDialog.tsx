import { useEffect, useRef, useState } from "react";

import { StageAcvFields } from "@/features/plan/StageAcvFields";
import { acvRecorder, checkAcv, startingAcv, type AcvDraft } from "@/features/plan/stageAcv";
import type { DealOptions } from "@/shared/api/generated/model";
import { useGetDeal } from "@/shared/api/generated/deals/deals";
import { hasFlag } from "@/shared/lib/picklists";
import { useMe } from "@/shared/session/me";
import { useVoiceNote } from "@/features/sourcing/useVoiceNote";
import { Button, Dialog, Field, Input, MultiSelect, Skeleton } from "@/shared/ui";
import { closeFields, closeProblem, freshClose, stageAsks, type CloseDraft } from "./stageClose";
import { MoveReadiness } from "./MoveReadiness";
import { useReadiness } from "./readiness";
import { StageCloseFields } from "./StageCloseFields";
import { StageRequestPanel } from "./StageRequestPanel";
import { useMoveDeal, type Move } from "./useMoveDeal";
import { useRefreshDeals } from "./useRefreshDeals";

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

/**
 * Confirm a stage move, asking only what the target stage needs (per the
 * workspace's stage rules): a close reason, use cases, a value, the first-year ACV,
 * and the MEDDPICC it asks for, which a move short of it can't skip: the AE fixes
 * it or asks the Head of Sales, who can let it through.
 */
export function StageMoveDialog({ move, options, onClose }: Props) {
  const to = move?.to ?? "";
  const label = (id: string) => options?.stages.find((stage) => stage.id === id)?.label ?? id;
  const asks = stageAsks(options, to);
  const needsUseCase = hasFlag(options?.stage_rules, to, "requires_use_case");
  const needsAcv = hasFlag(options?.stage_rules, to, "requires_first_year_acv");
  // The ACV step asks for the value itself when the deal has none, so the value rule only asks on its own.
  const valueRule = hasFlag(options?.stage_rules, to, "requires_value") && !needsAcv;
  const readiness = useReadiness(move?.deal.id ?? "", to || undefined, Boolean(move));
  const gated = Boolean(readiness.data && !readiness.data.exempt && readiness.data.items.length);
  // Discovery done and Demo done are the first time there's a fair number to give: asked, not insisted on.
  const offersValue = (to === "demo_done" || to === "discovery_done") && !valueRule && !needsAcv;
  const detail = useGetDeal(move?.deal.id ?? "", { query: { enabled: Boolean(move) } });
  const noValueYet = Boolean(detail.data) && !(Number(detail.data?.value) > 0);
  const needsValue = valueRule && noValueYet;
  const asksValue = offersValue && noValueYet;
  const { data: me } = useMe();
  const [close, setClose] = useState<CloseDraft>(() => freshClose(to));
  const [useCases, setUseCases] = useState<string[]>([]);
  const [acv, setAcv] = useState<AcvDraft>({ acv: "", value: "" });
  const [value, setValue] = useState("");
  const voice = useVoiceNote();
  const save = useMoveDeal();
  const refresh = useRefreshDeals();

  // The form starts again only for another deal or stage. The board and the deal refetch in the background and hand
  // this a new `move` object each time; keying on that would wipe what the rep has typed.
  const moveKey = move ? `${move.deal.id}:${move.to}` : "";
  const seededAcv = useRef("");
  useEffect(() => {
    setClose(freshClose(move?.to ?? "", new Date(), stageAsks(options, move?.to ?? "")));
    setValue("");
    setUseCases(move?.deal.use_case ?? []);
    voice.clear();
    seededAcv.current = "";
    // Starting again for each move; the options don't change under it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [moveKey]);
  useEffect(() => {
    // The ACV starts from the deal once per move; a later refetch of the deal doesn't overwrite what was typed.
    if (detail.data && moveKey && seededAcv.current !== moveKey) {
      seededAcv.current = moveKey;
      setAcv(startingAcv(detail.data));
    }
  }, [detail.data, moveKey]);

  if (!move) return null;
  const acvCheck = needsAcv && detail.data ? checkAcv(detail.data, acvRecorder(me, detail.data), acv) : null;
  const amount = Number(value.replace(/[^0-9.]/g, ""));
  // Why the button is off, in words, so a rep never faces a dead button.
  const blocker = voice.recording
    ? "Finish the recording first."
    : (closeProblem(asks, close, new Date(), Boolean(voice.note)) ??
      (needsUseCase && useCases.length === 0 ? "Pick at least one use case" : needsAcv && !acvCheck?.ready ? "Fill in the first-year ACV" : needsValue && !(amount > 0) ? "Enter a deal value" : null));
  const incomplete = blocker !== null || (valueRule && detail.isLoading);
  // While it's checking, nothing moves; if the check itself fails, the move's own check on the server still holds.
  const short = !readiness.isError && (!readiness.data || !(readiness.data.exempt || readiness.data.ready));
  const confirm = (override?: Move["override"]) =>
    save.mutate(
      {
        dealId: move.deal.id,
        dealName: move.deal.name,
        accountId: move.deal.account?.id ?? null,
        to,
        toLabel: label(to),
        ...closeFields(asks, close),
        audio: asks.needsNote ? voice.note : null,
        override,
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
          <Button variant="primary" data-tour="stage-move-confirm" loading={save.isPending} disabled={incomplete || short} onClick={() => confirm()}>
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
        {readiness.isLoading ? <Skeleton className="h-24" /> : null}
        {gated ? <MoveReadiness deal={detail.data} readiness={readiness.data} options={options} reading={readiness.reading} readAgain={readiness.readAgain} onSaved={() => refresh(move.deal.id)} /> : null}
        {readiness.data && (gated || readiness.data.request) ? (
          <StageRequestPanel
            dealId={move.deal.id}
            readiness={readiness.data}
            busy={save.isPending}
            onApprove={incomplete || readiness.data.request?.to_stage !== to ? undefined : (requestId, note) => confirm({ requestId, note })}
            onMoveAnyway={incomplete ? undefined : (reason) => confirm({ moveAnywayReason: reason })}
            onChanged={() => {
              refresh(move.deal.id);
              onClose();
            }}
          />
        ) : null}
        {blocker ? (
          <p role="status" data-testid="move-blocker" className="text-sm text-fg-muted">
            {blocker}
          </p>
        ) : null}
        {!asks.needsNote && !asks.asksReason && !asks.asksRevisit && !asks.asksDoNotTarget && !needsUseCase && !needsAcv && !needsValue && !asksValue && !gated ? <p className="text-sm text-fg-muted">The move is logged in the deal's history and timeline.</p> : null}
      </div>
    </Dialog>
  );
}
