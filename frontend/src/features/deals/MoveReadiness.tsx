import { AlertTriangle, CheckCircle2, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";

import type { DealDetail, DealOptions, ItemCheck, Readiness } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { updateDeal } from "@/shared/api/legacy";
import { cn } from "@/shared/lib/cn";
import { formatRelative } from "@/shared/lib/format";
import { Button, Segmented, Skeleton, Textarea, toast } from "@/shared/ui";
import { itemLine, levelChoices } from "./readiness";

interface Draft {
  level: number;
  notes: string;
}

interface Props {
  deal: DealDetail | undefined;
  readiness: Readiness | undefined;
  options: DealOptions | undefined;
  reading: boolean;
  /** Read the notes again, once what the rep changed is saved. */
  readAgain: () => Promise<unknown>;
  /** The deal changed: refresh what shows it. */
  onSaved: () => void;
}

function Item({ item, readAt, draft, options, onChange }: { item: ItemCheck; readAt: string | null | undefined; draft: Draft; options: DealOptions | undefined; onChange: (draft: Draft) => void }) {
  const hint = options?.meddpicc_dimensions.find((d) => d.value === item.key)?.hint ?? undefined;
  return (
    <div data-tour={`move-item-${item.key}`} className={cn("flex min-w-0 flex-col gap-1.5 rounded-lg border p-3", item.state === "ok" ? "border-line" : "border-warning/50 bg-warning/5")}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="flex items-center gap-1.5 text-sm font-medium text-fg">
          {item.state === "ok" ? <CheckCircle2 aria-hidden className="size-4 text-success" /> : <AlertTriangle aria-hidden className="size-4 text-warning" />}
          {item.label}
        </span>
        <span className="text-xs text-fg-muted">{itemLine(item)}</span>
      </div>
      <p className="flex items-start gap-1.5 text-xs text-fg-muted">
        <Sparkles aria-hidden className="mt-0.5 size-3 shrink-0 text-accent" />
        <span>{item.why ? `Beacon AI${readAt ? `, ${formatRelative(readAt)}` : ""}: ${item.why}` : "Beacon AI hasn't said anything about this item since it last changed."}</span>
      </p>
      {item.state === "ok" ? null : (
        <>
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <span className="text-xs text-fg-muted">Your level</span>
            {/* On a phone the four levels are wider than the dialog: they scroll on their own, not the dialog. */}
            <div className="max-w-full overflow-x-auto">
              <Segmented label={`${item.label} level`} options={levelChoices(options, item.key)} value={String(draft.level)} onChange={(value) => onChange({ ...draft, level: Number(value) })} />
            </div>
          </div>
          <Textarea aria-label={`${item.label} notes`} placeholder={hint ? `${hint} What was said or done, by whom and when?` : "What was said or done, by whom and when?"} value={draft.notes} onChange={(event) => onChange({ ...draft, notes: event.target.value })} />
        </>
      )}
    </div>
  );
}

/**
 * What the stage asks of MEDDPICC, where the AE's level and the notes stand on each, and a place to fix what's short.
 * The AE sets the level; Beacon AI only says whether the notes back it, and reads them again once they're saved.
 */
export function MoveReadiness({ deal, readiness, options, reading, readAgain, onSaved }: Props) {
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [saving, setSaving] = useState(false);
  const dimensions = new Map((deal?.meddpicc.dimensions ?? []).map((d) => [d.key, d]));
  const startOf = (key: string): Draft => ({ level: dimensions.get(key)?.level ?? 0, notes: dimensions.get(key)?.notes ?? "" });
  useEffect(() => setDrafts({}), [readiness?.stage, deal?.id]);

  if (!readiness || !deal) return <Skeleton className="h-32" />;
  if (readiness.exempt || !readiness.items.length) return null;
  const changed = Object.entries(drafts).filter(([key, draft]) => draft.level !== startOf(key).level || draft.notes.trim() !== startOf(key).notes.trim());
  const save = async () => {
    setSaving(true);
    const at = new Date().toISOString();
    try {
      await updateDeal(deal.id, {
        qualification: {
          meddpicc: Object.fromEntries(changed.filter(([key, draft]) => draft.level !== startOf(key).level).map(([key, draft]) => [key, draft.level])),
          meddpicc_details: Object.fromEntries(changed.filter(([key, draft]) => draft.notes.trim() !== startOf(key).notes.trim()).map(([key, draft]) => [key, { notes: draft.notes.trim(), updated_at: at }])),
          meddpicc_reviewed_at: at,
        },
      });
      onSaved();
      await readAgain();
      setDrafts({});
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save the MEDDPICC");
    } finally {
      setSaving(false);
    }
  };
  const short = readiness.items.filter((item) => item.state !== "ok").length;
  return (
    <div className="flex flex-col gap-3" data-tour="move-readiness">
      <p className="text-sm text-fg-muted">
        {short
          ? `${readiness.stage_label} asks for this MEDDPICC, with the stages before it. ${short === 1 ? "One item is" : `${short} items are`} short: set your level and say what shows it, and Beacon AI reads the notes again.`
          : `${readiness.stage_label} asks for this MEDDPICC, and the deal has it.`}
      </p>
      {reading ? <p className="text-xs text-fg-muted">Beacon AI is reading the notes…</p> : null}
      {readiness.read_note ? <p className="text-xs text-warning">{readiness.read_note}</p> : null}
      {readiness.items.map((item) => (
        <Item key={item.key} item={item} readAt={readiness.read_at} draft={drafts[item.key] ?? startOf(item.key)} options={options} onChange={(draft) => setDrafts({ ...drafts, [item.key]: draft })} />
      ))}
      {short ? (
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" data-tour="move-check-again" loading={saving || reading} disabled={!changed.length && !readiness.read_note} onClick={() => void (changed.length ? save() : readAgain())}>
            {changed.length ? "Save and check again" : "Check again"}
          </Button>
          <span className="text-xs text-fg-subtle">Hover a level to see what it means.</span>
        </div>
      ) : null}
    </div>
  );
}
