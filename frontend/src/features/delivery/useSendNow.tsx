import { useState } from "react";

import { useWatchtowerGate } from "@/features/reach/WatchtowerUpdate";
import { approveOutreachDraft, sendOutreachStepNow } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { theirClock } from "@/shared/lib/zones";
import { Button, Dialog, toast } from "@/shared/ui";

export interface SendNowStep {
  id: string;
  channel: string;
  name: string;
  timezone?: string | null;
  /** When it would go by itself, for "Keep for 9:05 am their time". */
  scheduled_for?: string | null;
}

const isEmail = (channel: string) => channel === "email" || channel === "reply_email";
const AFTER_HOURS = "after hours where they are";

/**
 * Send now (spec 43): an email asks first when it's after hours for them, with the choice to keep it for its proper time. An out-of-date
 * Watchtower stops it, like any send. What the server won't allow (the inbox's limit, do not contact, a bounce) comes back as it says.
 */
export function useSendNow(onDone: () => void) {
  const watchtower = useWatchtowerGate();
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState<{ step: SendNowStep; approve: boolean } | null>(null);

  const go = async (step: SendNowStep, approve: boolean, afterHoursOk: boolean) => {
    setBusy(true);
    try {
      await sendOutreachStepNow(step.id, { approve, after_hours_ok: afterHoursOk });
      setAsking(null);
      toast.success("Going now", { description: isEmail(step.channel) ? "It goes from your outreach inbox within a minute." : "It's first on your list: open it on LinkedIn, send it, then press Mark sent." });
      onDone();
    } catch (error) {
      const words = isApiError(error) ? error.message : "It didn't go";
      // Their zone wasn't known here, so the server is the one to say it's late there.
      if (!afterHoursOk && words.toLowerCase().includes(AFTER_HOURS)) setAsking({ step, approve });
      else toast.error(words);
    } finally {
      setBusy(false);
    }
  };
  const keep = async () => {
    if (!asking) return;
    if (asking.approve) {
      setBusy(true);
      try {
        await approveOutreachDraft(asking.step.id);
        onDone();
      } catch (error) {
        toast.error(isApiError(error) ? error.message : "It wasn't approved");
      } finally {
        setBusy(false);
      }
    }
    setAsking(null);
  };
  const send = (step: SendNowStep, approve = false) => {
    if (!watchtower.pass()) return;
    if (isEmail(step.channel) && theirClock(step.timezone)?.afterHours) {
      setAsking({ step, approve });
      return;
    }
    void go(step, approve, false);
  };

  const clock = asking ? theirClock(asking.step.timezone) : null;
  const later = asking?.step.scheduled_for ? theirClock(asking.step.timezone, new Date(asking.step.scheduled_for), false) : null;
  const notice = (
    <>
      {asking ? (
        <Dialog
          open
          onOpenChange={(open) => !open && setAsking(null)}
          title="Send now anyway?"
          footer={
            <>
              <Button variant="ghost" disabled={busy} onClick={() => void keep()}>
                {later ? `Keep for ${later.time} their time` : "Keep it for their working hours"}
              </Button>
              <Button variant="primary" loading={busy} onClick={() => void go(asking.step, asking.approve, true)}>
                Send now
              </Button>
            </>
          }
        >
          <p className="text-sm text-fg">{clock ? `It's ${clock.time} for ${asking.step.name} (${clock.region}).` : `It's after hours for ${asking.step.name}.`} Send now anyway?</p>
        </Dialog>
      ) : null}
      {watchtower.notice}
    </>
  );
  return { send, busy, notice };
}
