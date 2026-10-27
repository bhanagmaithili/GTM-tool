import { CircleAlert } from "lucide-react";
import { useState } from "react";

import type { MeetingDetail, MeetingOptions } from "@/shared/api/generated/model";
import { setCallLevel } from "@/shared/api/legacyMeetings";
import { cn } from "@/shared/lib/cn";
import { formatRelative } from "@/shared/lib/format";
import { Button, Segmented, toast } from "@/shared/ui";
import { errorText, useRefreshMeetings } from "./useMeetingActions";

interface Props {
  meeting: MeetingDetail;
  options: MeetingOptions | undefined;
  canEdit: boolean;
  now: Date;
}

/** The Sales SOP's L1/L2/L3 (stage 04): who's in the room decides how to run the call. */
export function CallLevelCard({ meeting: m, options, canEdit, now }: Props) {
  const refresh = useRefreshMeetings();
  const [saving, setSaving] = useState(false);
  const suggestion = m.level.suggestion;
  const manual = m.level.source === "manual";
  const level = m.call_level ?? suggestion.level;
  const guide = options?.call_levels.find((option) => option.value === level)?.hint?.split("\n") ?? [];
  const save = async (next: string | null) => {
    setSaving(true);
    try {
      await setCallLevel(m.id, next);
      refresh(m.id);
      toast.success(next ? `Set to ${next}` : "Back to the suggested level");
    } catch (error) {
      toast.error(errorText(error, "The call level didn't save"));
    } finally {
      setSaving(false);
    }
  };

  if (m.internal || !suggestion.external_count) {
    return <p className="rounded-lg border border-line p-3 text-sm text-fg-muted">No one from their side is on the invite, so there's no call level to set.</p>;
  }
  return (
    <div className="flex flex-col gap-2.5 rounded-lg border border-line p-3">
      <div className="flex flex-wrap items-center gap-2">
        {canEdit ? (
          <Segmented
            label="Call level"
            options={(options?.call_levels ?? []).map((option) => ({ value: option.value, label: option.label }))}
            value={m.call_level ?? ""}
            onChange={(next) => void (next !== m.call_level && save(next))}
          />
        ) : (
          <span className="text-sm font-semibold text-fg">{level ?? "Not set"}</span>
        )}
        <span className="text-xs text-fg-muted">
          {manual
            ? `Set by ${m.level.set_by?.name ?? "an AE"}${m.level.set_at ? ` ${formatRelative(m.level.set_at, now)}` : ""}`
            : m.call_level
              ? "Suggested from the invite"
              : "Not set yet"}
        </span>
        {canEdit && manual ? (
          <Button size="sm" variant="ghost" loading={saving} onClick={() => void save(null)} className="ml-auto">
            Use the suggestion
          </Button>
        ) : null}
      </div>
      {guide.length ? (
        <dl className="grid gap-1 text-sm">
          <div className="text-fg">{guide[0]}</div>
          {guide.slice(1).map((line) => {
            const [label, ...rest] = line.split(":");
            return rest.length ? (
              <div key={line} className="flex gap-1.5">
                <dt className="shrink-0 font-medium text-fg-muted">{label}:</dt>
                <dd className="text-fg">{rest.join(":").trim()}</dd>
              </div>
            ) : (
              <div key={line}>{line}</div>
            );
          })}
        </dl>
      ) : null}
      <p className={cn("flex items-start gap-1.5 text-xs", suggestion.confidence === "low" ? "text-warning" : "text-fg-muted")}>
        {suggestion.confidence === "low" ? <CircleAlert aria-hidden className="mt-px size-3.5 shrink-0" /> : null}
        <span>
          {suggestion.level && m.call_level && suggestion.level !== m.call_level
            ? `The invite now reads as ${suggestion.level}: ${suggestion.rationale} ${manual ? `That's different from the ${m.call_level} chosen at prep.` : `Pick ${suggestion.level} to confirm it, or keep ${m.call_level}.`}`
            : `The invite reads as ${suggestion.level ?? "no level"}: ${suggestion.rationale}`}
        </span>
      </p>
    </div>
  );
}
