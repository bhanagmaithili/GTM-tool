import { useState } from "react";

import type { CallOptions, PicklistOption } from "@/shared/api/generated/model";
import { callLogged } from "@/shared/api/generated/calling/calling";
import { updateDeal } from "@/shared/api/legacy";
import { createActivity, createReminder, saveProspectCall } from "@/shared/api/legacyCalls";
import { labelOf } from "@/shared/lib/picklists";
import { toast } from "@/shared/ui";
import { callSummary, fromLocalInput, needsFollowUp, statusAfterCall } from "./callRules";
import { useRefreshTouches } from "./useRefreshTouches";
import type { Recorder } from "./useRecorder";

export interface CallDraft {
  outcome: string;
  disposition: string;
  notes: string;
  /** datetime-local value; required when the disposition needs a follow-up. */
  followUp: string;
  /** Deal calls only: the deal's next step after this call. */
  nextStep: string;
}

export interface CallSubject {
  /** Who was called. On a deal, the stakeholder picked (or nobody). */
  prospect: { id: string; name: string; status: string | null; accountId: string | null } | null;
  deal: { id: string; name: string; nextStep: string | null } | null;
  /** Opened from a sequence step: saving completes it and schedules the next. */
  cadenceTaskId?: string;
  /** Prospect statuses as the workspace labels them, for the confirmation. */
  statusOptions?: PicklistOption[];
  /** Which tool made the call (spec 54.4), and for Aircall the dial that Aircall's own report joins. */
  tool?: "phone" | "aircall";
  dialId?: string | null;
}

/**
 * Saving a call, in the classic order: the recording first (so it attaches to
 * this call), then the prospect's call fields (the server derives the sequence
 * status, stops outreach on dead ends and suggests a deal on a booking), the
 * timeline entry, the follow-up reminder, and on a deal its next step.
 */
export function useLogCall(options: CallOptions | undefined, recorder: Recorder, meId: string | undefined) {
  const refresh = useRefreshTouches();
  const [saving, setSaving] = useState(false);

  const save = async (subject: CallSubject, draft: CallDraft): Promise<boolean> => {
    const dispositions = options?.dispositions;
    const followUpAt = needsFollowUp(dispositions, draft.disposition) ? fromLocalInput(draft.followUp) : null;
    if (needsFollowUp(dispositions, draft.disposition) && !followUpAt) {
      toast.error("Pick when to follow up");
      return false;
    }
    setSaving(true);
    let recordingId: string | null;
    try {
      recordingId = await recorder.finish();
    } catch (error) {
      setSaving(false);
      toast.error("The recording didn't upload", {
        description: `${error instanceof Error ? error.message : ""} Save again to log the call without it.`.trim(),
      });
      return false;
    }

    const { prospect, deal } = subject;
    const now = new Date().toISOString();
    const label = labelOf(dispositions, draft.disposition) ?? draft.disposition;
    const nextStatus = prospect && !deal ? statusAfterCall(dispositions, draft.disposition, prospect.status) : undefined;
    try {
      if (prospect && !deal) {
        await saveProspectCall(prospect.id, {
          call_status: draft.outcome,
          call_disposition: draft.disposition,
          call_notes: draft.notes.trim() || null,
          call_last_at: now,
          ...(followUpAt ? { next_followup_at: followUpAt } : {}),
          ...(nextStatus ? { account_status: nextStatus } : {}),
          ...(subject.cadenceTaskId ? { cadence_task_id: subject.cadenceTaskId } : {}),
        });
      }
      const logged = createActivity({
        type: "call",
        source: "manual",
        medium: "call",
        content: callSummary(label, prospect?.name || deal?.name || "this prospect", draft.notes),
        ...(prospect ? { contact_id: prospect.id } : {}),
        ...(deal ? { deal_id: deal.id } : {}),
        call_outcome: draft.outcome,
        event_metadata: {
          event_type: "manual_call_logged",
          call_disposition: draft.disposition,
          call_status: draft.outcome,
          followup_at: followUpAt,
          logged_at: now,
          call_tool: subject.tool ?? "phone",
          ...(recordingId ? { recording_id: recordingId } : {}),
        },
      });
      let entry: { id: string } | null;
      if (deal) {
        entry = await logged;
        const nextStep = draft.nextStep.trim();
        const patch = {
          ...(nextStep && nextStep !== (deal.nextStep ?? "") ? { next_step: nextStep } : {}),
          ...(followUpAt ? { next_step_due_at: followUpAt } : {}),
        };
        if (Object.keys(patch).length) await updateDeal(deal.id, patch);
      } else {
        // The prospect's call fields are saved; a missing timeline entry shouldn't undo that.
        entry = await logged.catch(() => {
          toast.warning("The call is saved, but its timeline entry didn't save");
          return null;
        });
      }
      // Aircall's report of this call lands on the same entry rather than a second one.
      if (entry && subject.dialId) await callLogged(subject.dialId, { activity_id: entry.id }).catch(() => undefined);
    } catch (error) {
      setSaving(false);
      toast.error(error instanceof Error ? error.message : "The call didn't save");
      return false;
    }

    if (followUpAt && prospect) {
      const note = `Follow-up call: ${label}${draft.notes.trim() ? ` · ${draft.notes.trim()}` : ""}`;
      await createReminder({
        contact_id: prospect.id,
        ...(prospect.accountId ? { company_id: prospect.accountId } : {}),
        note: note.slice(0, 500),
        due_at: followUpAt,
        ...(meId ? { assigned_to_id: meId } : {}),
      }).catch(() => toast.warning("The follow-up reminder didn't save; set one by hand"));
    }
    setSaving(false);
    refresh({ prospectId: prospect?.id, dealId: deal?.id });
    toast.success(`Call logged: ${label}`, nextStatus ? { description: `${prospect?.name} is now ${labelOf(subject.statusOptions, nextStatus)}` } : undefined);
    return true;
  };

  return { save, saving };
}
