import { Check } from "lucide-react";
import { useState } from "react";

import type { PicklistOption, ProspectListItem } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { createActivity, saveLinkedInStatus } from "@/shared/api/legacyCalls";
import { cn } from "@/shared/lib/cn";
import { toast } from "@/shared/ui";

interface Props {
  prospect: ProspectListItem;
  outcomes: PicklistOption[] | undefined;
  onLogged: () => void;
}

/** One tap per LinkedIn step: it sets the prospect's LinkedIn status and logs the touch, as "Log a LinkedIn touch" does. */
export function LinkedInStatus({ prospect, outcomes, onLogged }: Props) {
  const [saving, setSaving] = useState<string | null>(null);
  const log = async (option: PicklistOption) => {
    setSaving(option.value);
    try {
      await saveLinkedInStatus(prospect.id, option.value);
      await createActivity({
        type: "linkedin",
        medium: "linkedin",
        source: "manual",
        content: option.label,
        contact_id: prospect.id,
        event_metadata: { linkedin_action: option.value, logged_via: "extension" },
      });
      toast.success(`Logged: ${option.label}`);
      onLogged();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save. Try again.");
    } finally {
      setSaving(null);
    }
  };

  return (
    <div className="flex flex-wrap gap-1.5" role="group" aria-label="Log a LinkedIn step">
      {(outcomes ?? []).map((option) => {
        const current = prospect.linkedin_status === option.value;
        return (
          <button
            key={option.value}
            type="button"
            disabled={saving !== null}
            onClick={() => void log(option)}
            aria-pressed={current}
            className={cn(
              "inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors disabled:opacity-60",
              current ? "border-accent/40 bg-accent-soft text-fg" : "border-line text-fg-muted hover:border-fg-subtle hover:text-fg",
            )}
          >
            {current ? <Check aria-hidden className="size-3" /> : null}
            {saving === option.value ? "Saving…" : option.label}
          </button>
        );
      })}
    </div>
  );
}
