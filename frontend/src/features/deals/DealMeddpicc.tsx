import { Sparkles } from "lucide-react";

import type { DealDetail, DealOptions, ItemCheck, MeddpiccDimension } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatRelative } from "@/shared/lib/format";
import { Button, InlineEdit, Segmented, Tag, Tooltip, type TagColor } from "@/shared/ui";
import { MeddpiccStagePanel } from "./MeddpiccStagePanel";
import { LEVEL_NAMES, askedLine, definitionOf, levelChoices, useReadiness } from "./readiness";
import type { SaveDeal } from "./useDealPatch";

const FLAG: Record<string, { color: TagColor; label: string }> = {
  green: { color: "green", label: "Green" },
  yellow: { color: "amber", label: "Yellow" },
  red: { color: "red", label: "Red" },
};

interface DimensionProps {
  dimension: MeddpiccDimension;
  asked: ItemCheck | undefined;
  options: DealOptions | undefined;
  canEdit: boolean;
  save: SaveDeal;
}

function BeaconRead({ dimension }: { dimension: MeddpiccDimension }) {
  if (dimension.supports !== null && dimension.supports !== undefined) {
    const sources = dimension.supports_sources ?? [];
    const where = sources.length ? ` (${sources.join(", ")})` : "";
    return (
      <p className="flex items-start gap-1.5 text-xs text-fg-muted">
        <Sparkles aria-hidden className="mt-0.5 size-3 shrink-0 text-accent" />
        <span>
          Beacon AI{dimension.read_at ? `, ${formatRelative(dimension.read_at)}` : ""}: the notes back <span className="font-medium text-fg">{LEVEL_NAMES[dimension.supports]}</span>. {dimension.supports_why}
          {where}
        </span>
      </p>
    );
  }
  if (!dimension.ai_reason) {
    // Written on, but no read speaks to it yet: say so, rather than nothing (ABBYY, 4 Nov).
    if (!(dimension.notes || dimension.summary || dimension.level > 0)) return null;
    return (
      <p className="flex items-start gap-1.5 text-xs text-fg-muted">
        <Sparkles aria-hidden className="mt-0.5 size-3 shrink-0 text-accent" />
        <span>Beacon AI hasn&apos;t read this item since it last changed. It reads it when a stage move asks for it, or the next morning.</span>
      </p>
    );
  }
  return (
    <p className="flex items-start gap-1.5 text-xs text-fg-muted">
      <Sparkles aria-hidden className="mt-0.5 size-3 shrink-0 text-accent" />
      <span>
        Beacon AI: {dimension.ai_reason}
        {dimension.ai_confidence ? ` (${dimension.ai_confidence} confidence)` : ""}
      </span>
    </p>
  );
}

function Dimension({ dimension, asked, options, canEdit, save }: DimensionProps) {
  const hint = options?.meddpicc_dimensions.find((d) => d.value === dimension.key)?.hint ?? undefined;
  const levels = levelChoices(options, dimension.key);
  const meaning = dimension.level > 0 ? definitionOf(options, dimension.key, dimension.level) : undefined;
  return (
    <article className={cn("flex flex-col gap-2 rounded-lg border p-3.5", asked && asked.state !== "ok" ? "border-warning/50" : "border-line")} data-tour={`meddpicc-${dimension.key}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span aria-hidden className={cn("size-2 rounded-full", dimension.flag === "green" ? "bg-success" : dimension.flag === "yellow" ? "bg-warning" : "bg-danger")} />
          <h3 className="text-sm font-semibold text-fg">{dimension.label}</h3>
          {dimension.scored ? <Tag color={FLAG[dimension.flag].color}>{FLAG[dimension.flag].label}</Tag> : null}
        </div>
        {canEdit ? (
          <Segmented
            label={`${dimension.label} level`}
            options={levels}
            value={String(dimension.level)}
            onChange={(value) => void save({ qualification: { meddpicc: { [dimension.key]: Number(value) }, meddpicc_reviewed_at: new Date().toISOString() } }).catch(() => undefined)}
          />
        ) : (
          <Tag>{levels[dimension.level]?.label ?? dimension.level}</Tag>
        )}
      </div>
      {asked ? <p className={cn("text-xs font-medium", asked.state === "ok" ? "text-success" : "text-warning")}>{askedLine(asked)}</p> : null}
      {canEdit && dimension.level === 0 && (dimension.notes || dimension.summary) ? (
        // Writing on an item doesn't set its level, and only the AE does (P0, 4 Nov: deals held with Pain written but no level).
        <p className="flex flex-wrap items-center gap-2 text-xs text-warning" data-tour={`meddpicc-${dimension.key}-set-level`}>
          It has notes but no level yet, so stage moves don't count it.
          <Button size="xs" onClick={() => void save({ qualification: { meddpicc: { [dimension.key]: 1 }, meddpicc_reviewed_at: new Date().toISOString() } }).catch(() => undefined)}>
            Set to {levels[1]?.label ?? LEVEL_NAMES[1]}
          </Button>
        </p>
      ) : null}
      {hint ? <p className="text-xs text-fg-muted">{hint}</p> : null}
      {meaning ? <p className="text-xs text-fg-subtle">{LEVEL_NAMES[dimension.level]} means: {meaning}</p> : null}
      <div>
        <span className="text-xs font-medium text-fg-muted">Rep notes and evidence</span>
        <InlineEdit
          kind="textarea"
          label={`${dimension.label} evidence`}
          emptyLabel="What was said or done, by whom and when?"
          value={dimension.notes}
          readOnly={!canEdit}
          onSave={(value) => save({ qualification: { meddpicc_details: { [dimension.key]: { notes: value, updated_at: new Date().toISOString() } } } })}
        />
        {dimension.updated_at ? <span className="text-2xs text-fg-subtle">Updated {formatRelative(dimension.updated_at)}</span> : null}
      </div>
      {dimension.summary || dimension.contact_name ? (
        <p className="rounded-md bg-surface-raised px-2.5 py-1.5 text-xs text-fg">
          {dimension.summary}
          {dimension.contact_name ? <span className="text-fg-muted"> · {dimension.contact_name}</span> : null}
        </p>
      ) : null}
      <BeaconRead dimension={dimension} />
    </article>
  );
}

/** The qualification on one screen: what the stage asks, score, forecast, what's red, and each item's evidence. */
export function DealMeddpicc({ deal, options, canEdit, save }: { deal: DealDetail; options: DealOptions | undefined; canEdit: boolean; save: SaveDeal }) {
  const m = deal.meddpicc;
  const readiness = useReadiness(deal.id, undefined);
  const asked = new Map((readiness.data?.items ?? []).map((item) => [item.key, item]));
  const scored = m.dimensions.filter((d) => d.scored);
  const extra = m.dimensions.filter((d) => !d.scored);
  const evidenced = scored.filter((d) => d.level > 0 && (d.notes || d.summary || d.contact_name)).length;
  const card = (dimension: MeddpiccDimension) => <Dimension key={dimension.key} dimension={dimension} asked={asked.get(dimension.key)} options={options} canEdit={canEdit} save={save} />;
  return (
    <div className="flex flex-col gap-5 py-5">
      <MeddpiccStagePanel deal={deal} readiness={readiness.data} reading={readiness.reading} readAgain={readiness.readAgain} />
      <div className="flex flex-wrap items-center gap-x-6 gap-y-3 rounded-lg border border-line px-4 py-3">
        <Tooltip content="Only dimensions with written evidence count, out of 24 points.">
          <div>
            <div className="text-xs text-fg-muted">Score</div>
            <div className="text-2xl font-semibold tracking-tight text-fg tabular-nums">{m.score === null ? "—" : `${m.score}%`}</div>
            <div className="text-xs text-fg-subtle">{evidenced} of 8 evidenced</div>
          </div>
        </Tooltip>
        <div>
          <div className="text-xs text-fg-muted">Forecast</div>
          <div className="text-lg font-semibold text-fg capitalize">{m.forecast_category.replace("_", " ")}</div>
          <div className="flex gap-1.5 text-xs">
            <Tag color="green">{m.green} green</Tag>
            <Tag color="amber">{m.yellow} yellow</Tag>
            <Tag color="red">{m.red} red</Tag>
          </div>
        </div>
        <div className="min-w-0 flex-1 basis-60 text-sm">
          {m.blockers.length ? (
            <p>
              <span className="font-medium text-danger">Reds to resolve:</span> <span className="text-fg">{m.blockers.join(", ")}</span>
            </p>
          ) : null}
          {m.yellows.length ? (
            <p>
              <span className="font-medium text-warning">Yellows to confirm in writing:</span> <span className="text-fg">{m.yellows.join(", ")}</span>
            </p>
          ) : null}
          {!m.blockers.length && !m.yellows.length ? <p className="font-medium text-success">Every dimension is confirmed with fresh evidence.</p> : null}
        </div>
      </div>
      <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">{scored.map(card)}</div>
      {extra.length ? (
        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold text-fg">Also asked by stage rules</h3>
          <p className="text-xs text-fg-muted">Stages can ask for these like the eight above, but the score and the forecast don&apos;t count them.</p>
          <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">{extra.map(card)}</div>
        </section>
      ) : null}
    </div>
  );
}
