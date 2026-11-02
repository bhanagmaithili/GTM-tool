import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { QualifyMeeting } from "@/features/plan/QualifyMeeting";
import { decideDealQualified, getGetMyDealCycleQueryKey } from "@/shared/api/generated/deal-cycle/deal-cycle";
import { getGetMyDayQueryKey } from "@/shared/api/generated/my-day/my-day";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, Field, Select, Textarea, toast } from "@/shared/ui";
import type { QualifyRow } from "../queue/types";

function DealDecision({ dealId, onDone }: { dealId: string; onDone: () => void }) {
  const [declining, setDeclining] = useState(false);
  const [reason, setReason] = useState("");
  const [stage, setStage] = useState("nurture");
  const [busy, setBusy] = useState(false);
  const decide = async (qualified: boolean) => {
    setBusy(true);
    try {
      await decideDealQualified(dealId, qualified ? { qualified: true } : { qualified: false, reason, stage: stage as "nurture" | "cold" });
      toast.success(qualified ? "Marked qualified" : "Marked not qualified");
      onDone();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="flex flex-col gap-3 text-sm">
      {declining ? (
        <>
          <Field label="Why isn't it qualified?">
            <Textarea rows={3} value={reason} onChange={(event) => setReason(event.target.value)} />
          </Field>
          <Field label="Where it goes" hint="The intent agent keeps watching it either way.">
            <Select value={stage} onChange={(event) => setStage(event.target.value)}>
              <option value="nurture">Nurture</option>
              <option value="cold">Cold</option>
            </Select>
          </Field>
        </>
      ) : null}
      <span className="flex flex-wrap justify-end gap-2">
        {declining ? (
          <>
            <Button size="sm" variant="ghost" onClick={() => setDeclining(false)}>
              Back
            </Button>
            <Button size="sm" variant="primary" loading={busy} disabled={reason.trim().length < 10} onClick={() => void decide(false)}>
              Mark not qualified
            </Button>
          </>
        ) : (
          <>
            <Button size="sm" onClick={() => setDeclining(true)}>
              Not qualified
            </Button>
            <Button size="sm" variant="primary" loading={busy} onClick={() => void decide(true)}>
              Qualified
            </Button>
          </>
        )}
      </span>
    </div>
  );
}

/**
 * The plan's first meeting (motion and checks, for the SDR's points) and the deal cycle's decision are stored apart and neither
 * closes the other, so a deal that has both asks both, one after the other, rather than leaving one behind.
 */
export function QualifyDialog({ row, onClose }: { row: QualifyRow; onClose: () => void }) {
  const queryClient = useQueryClient();
  const hasFirst = Boolean(row.firstMeeting);
  const needsDeal = Boolean(row.decision && row.dealId);
  const [step, setStep] = useState<"first" | "deal">(hasFirst ? "first" : "deal");
  const finish = () => {
    for (const key of [getGetMyDayQueryKey(), getGetMyDealCycleQueryKey()]) void queryClient.invalidateQueries({ queryKey: key });
    onClose();
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={`Qualified or not? · ${row.dealName}`}
      description={hasFirst && needsDeal ? (step === "first" ? "First the meeting, for the SDR's points, then the deal." : "Now the deal: this stops its reminders.") : undefined}
    >
      {step === "first" && row.firstMeeting ? (
        <QualifyMeeting
          meetingId={row.firstMeeting.meeting_id}
          onSaved={() => {
            if (needsDeal) setStep("deal");
            else finish();
          }}
        />
      ) : row.dealId ? (
        <DealDecision dealId={row.dealId} onDone={finish} />
      ) : null}
    </Dialog>
  );
}
