import { Radar, ArrowLeft, ArrowRightLeft, Check, ChevronRight, Copy, GitMerge, MoreHorizontal, PhoneCall, Trash2 } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import type { DealDetail, DealOptions } from "@/shared/api/generated/model";
import { formatDay, humanize } from "@/shared/lib/format";
import { money } from "@/shared/lib/money";
import { colorOf } from "@/shared/lib/picklists";
import { Button, InlineEdit, Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger, Tag, toast, Tooltip, type TagColor } from "@/shared/ui";
import { DealNameCheck } from "./DealNameCheck";
import type { SaveDeal } from "./useDealPatch";
import { Blinker } from "@/features/intent/HighIntent";
import { useCheckIntent } from "@/features/intent/useCheckIntent";
import { ZippyMenu } from "./ZippyMenu";
import { usePageWorkspace } from "@/shared/session/workspace";

const FORECAST: Record<string, { label: string; color: TagColor; hint: string }> = {
  commit: { label: "Commit", color: "green", hint: "All eight MEDDPICC dimensions are confirmed with fresh evidence" },
  best_case: { label: "Best case", color: "amber", hint: "Nothing missing, but some dimensions aren't confirmed in writing yet" },
  pipeline: { label: "Pipeline", color: "gray", hint: "At least one MEDDPICC dimension hasn't been started" },
};

interface Props {
  deal: DealDetail;
  options: DealOptions | undefined;
  canEdit: boolean;
  isAdmin: boolean;
  back: { to: string; label: string };
  /** Replaces the breadcrumb, e.g. the side panel's step and close buttons. */
  toolbar?: ReactNode;
  save: SaveDeal;
  onMove: (stage: string) => void;
  onDelete: () => void;
  /** The Head of Sales and admins: fold another deal at this account into this one. */
  onMerge?: () => void;
  onLogCall: () => void;
}

// Stages run in order, so anything from Discovery done (or Demo done) on, and not closed.
function needsAValue(deal: DealDetail, options: DealOptions | undefined): boolean {
  const stages = options?.stages ?? [];
  const heldAt = ["discovery_done", "demo_done"].map((id) => stages.findIndex((stage) => stage.id === id)).filter((index) => index >= 0);
  const from = heldAt.length ? Math.min(...heldAt) : -1;
  const at = stages.findIndex((stage) => stage.id === deal.stage);
  return !(Number(deal.value) > 0) && from >= 0 && at >= from && stages[at].group === "active";
}

/** What the deal is worth, where it stands, and the move to make next. */
export function DealHeader({ deal, options, canEdit, isAdmin, back, toolbar, save, onMove, onDelete, onMerge, onLogCall }: Props) {
  const checking = useCheckIntent();
  // A partner deal has no Sales forecast category or marketing-lead tag: those belong to Sales' qualification and sourcing.
  const partner = usePageWorkspace() === "partner";
  const stage = options?.stages.find((s) => s.id === deal.stage);
  // A forecast is a bet on an open deal: a won or lost one already has its answer.
  const forecast = stage?.group === "closed" ? undefined : FORECAST[deal.forecast_category];
  return (
    <header className="border-b border-line px-4 pt-3 pb-4 md:px-6">
      {toolbar ?? (
        <nav aria-label="Breadcrumb" className="mb-3 flex min-w-0 items-center gap-1 text-sm text-fg-muted">
          <Link to={back.to} className="inline-flex min-w-0 items-center gap-1 rounded hover:text-fg">
            <ArrowLeft className="size-3.5 shrink-0" /> <span className="truncate">{back.label}</span>
          </Link>
          <ChevronRight aria-hidden className="size-3.5 shrink-0 text-fg-subtle" />
          <span className="truncate text-fg">{deal.name}</span>
        </nav>
      )}

      <div className="flex flex-wrap items-start gap-x-4 gap-y-3">
        <div className="min-w-0 flex-1 basis-64">
          <div className="text-xl font-semibold tracking-tight text-fg">
            <InlineEdit label="Deal name" value={deal.name} readOnly={!canEdit} onSave={(value) => (value ? save({ name: value }) : Promise.reject(new Error("A deal needs a name")))} className="text-xl" />
          </div>
          <p className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-sm text-fg-muted">
            {deal.account ? (
              <Link to={`/accounts/${deal.account.id}`} className="text-fg hover:underline">
                {deal.account.name}
              </Link>
            ) : (
              <span className="text-warning">No account linked</span>
            )}
            <span aria-hidden>·</span>
            <span className="font-medium text-fg tabular-nums">{money(deal.value, deal.currency)}</span>
            {deal.owner ? (
              <>
                <span aria-hidden>·</span>
                <span>AE {deal.owner.name}</span>
              </>
            ) : null}
          </p>
          <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
            <Tag color={(stage?.color as TagColor | undefined) ?? "gray"} dot>
              {stage?.label ?? humanize(deal.stage)}
            </Tag>
            {deal.priority ? <Tag color={colorOf(options?.priorities, deal.priority)}>{deal.priority}</Tag> : null}
            {forecast && !partner ? (
              <Tooltip content={forecast.hint}>
                <span>
                  <Tag color={forecast.color}>Forecast: {forecast.label}</Tag>
                </span>
              </Tooltip>
            ) : null}
            {deal.name_mismatch ? <DealNameCheck deal={deal} canEdit={canEdit} /> : null}
            {needsAValue(deal, options) ? (
              <Tooltip content="This deal is past its demo with no value, so the pipeline and the forecast count it as nothing.">
                <span>
                  <Tag color="amber">No value yet</Tag>
                </span>
              </Tooltip>
            ) : null}
            {deal.high_intent ? <Blinker dealId={deal.id} title={deal.high_intent_title} kind={deal.high_intent_kind} blinking={deal.blinking} withTitle /> : null}
            {deal.do_not_target ? <Tag color="red">Do not target</Tag> : null}
            {deal.keep_watching === "no" && !deal.do_not_target ? <Tag>Not watched for intent</Tag> : null}
            {deal.keep_watching === "until" && deal.watch_until ? <Tag>Watched until {formatDay(deal.watch_until)}</Tag> : null}
            {deal.commit ? <Tag color="green">Committed</Tag> : null}
            {deal.stalled ? <Tag color="amber">Over stage limit · {deal.days_in_stage}d in stage</Tag> : null}
            {deal.is_marketing_lead && !partner ? <Tag color="green">Marketing lead</Tag> : null}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {canEdit ? <ZippyMenu deal={deal} options={options} /> : null}
          {canEdit ? (
            <Button size="sm" onClick={onLogCall}>
              <PhoneCall /> Log a call
            </Button>
          ) : null}
          {canEdit ? (
            <Menu>
              <MenuTrigger asChild>
                <Button data-tour="deal-move-stage" size="sm" variant="primary">
                  <ArrowRightLeft /> Move stage
                </Button>
              </MenuTrigger>
              <MenuContent className="max-h-96 overflow-y-auto">
                <MenuLabel>Move to</MenuLabel>
                {options?.stages.map((option) => (
                  <MenuItem key={option.id} data-tour={`stage-option-${option.id}`} disabled={option.id === deal.stage} onSelect={() => onMove(option.id)}>
                    <Check className={option.id === deal.stage ? "" : "invisible"} />
                    {option.label}
                  </MenuItem>
                ))}
              </MenuContent>
            </Menu>
          ) : null}
          <Menu>
            <MenuTrigger asChild>
              <Button size="icon" variant="secondary" aria-label="More actions">
                <MoreHorizontal />
              </Button>
            </MenuTrigger>
            <MenuContent>
              <MenuItem disabled={checking.busy} onSelect={() => void checking.check({ deal_id: deal.id })}>
                <Radar /> Check intent now
              </MenuItem>
              <MenuItem onSelect={() => void navigator.clipboard.writeText(`${window.location.origin}/deals/${deal.id}`).then(() => toast.success("Link copied"))}>
                <Copy /> Copy link
              </MenuItem>
              {isAdmin && onMerge ? (
                <>
                  <MenuSeparator />
                  <MenuItem onSelect={onMerge}>
                    <GitMerge /> Merge another deal into this one
                  </MenuItem>
                </>
              ) : null}
              {isAdmin ? (
                <>
                  <MenuSeparator />
                  <MenuItem onSelect={onDelete} className="text-danger">
                    <Trash2 /> Delete deal
                  </MenuItem>
                </>
              ) : null}
            </MenuContent>
          </Menu>
        </div>
      </div>
    </header>
  );
}
