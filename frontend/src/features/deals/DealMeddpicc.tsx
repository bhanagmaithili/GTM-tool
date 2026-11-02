import { Sparkles } from "lucide-react";

import type { DealDetail, DealOptions, MeddpiccDimension } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatRelative } from "@/shared/lib/format";
import { InlineEdit, Segmented, Tag, Tooltip, type TagColor } from "@/shared/ui";
import type { SaveDeal } from "./useDealPatch";

const FLAG: Record<string, { color: TagColor; label: string }> = {
  green: { color: "green", label: "Green" },
  yellow: { color: "amber", label: "Yellow" },
  red: { color: "red", label: "Red" },
};

function Dimension({ dimension, options, canEdit, save }: { dimension: MeddpiccDimension; options: DealOptions | undefined; canEdit: boolean; save: SaveDeal }) {
  const hint = options?.meddpicc_dimensions.find((d) => d.value === dimension.key)?.hint ?? undefined;
  const levels = (options?.meddpicc_levels ?? []).map((level) => ({ value: level.value, label: level.label }));
  return (
    <article className="flex flex-col gap-2 rounded-lg border border-line p-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span aria-hidden className={cn("size-2 rounded-full", dimension.flag === "green" ? "bg-success" : dimension.flag === "yellow" ? "bg-warning" : "bg-danger")} />
          <h3 className="text-sm font-semibold text-fg">{dimension.label}</h3>
          <Tag color={FLAG[dimension.flag].color}>{FLAG[dimension.flag].label}</Tag>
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
      {hint ? <p className="text-xs text-fg-muted">{hint}</p> : null}
      <div>
        <span className="text-xs font-medium text-fg-muted">Rep notes and evidence</span>
        <InlineEdit
          kind="textarea"
          label={`${dimension.label} evidence`}
          emptyLabel="What do we know, and how do we know it?"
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
      {dimension.ai_reason ? (
        <p className="flex items-start gap-1.5 text-xs text-fg-muted">
          <Sparkles aria-hidden className="mt-0.5 size-3 shrink-0 text-accent" />
          <span>
            Beacon AI: {dimension.ai_reason}
            {dimension.ai_confidence ? ` (${dimension.ai_confidence} confidence)` : ""}
          </span>
        </p>
      ) : null}
    </article>
  );
}

/** The qualification on one screen: score, forecast, what's red, and each dimension's evidence. */
export function DealMeddpicc({ deal, options, canEdit, save }: { deal: DealDetail; options: DealOptions | undefined; canEdit: boolean; save: SaveDeal }) {
  const m = deal.meddpicc;
  const evidenced = m.dimensions.filter((d) => d.level > 0 && (d.notes || d.summary || d.contact_name)).length;
  return (
    <div className="flex flex-col gap-5 py-5">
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
      <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
        {m.dimensions.map((dimension) => (
          <Dimension key={dimension.key} dimension={dimension} options={options} canEdit={canEdit} save={save} />
        ))}
      </div>
    </div>
  );
}
