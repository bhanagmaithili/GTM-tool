import { useEffect } from "react";

import type { ProspectDetail } from "@/shared/api/generated/model";
import { Button } from "@/shared/ui";
import { CallHistory } from "@/features/calls/CallHistory";
import { StepDeliveries } from "@/features/delivery/StepDeliveries";
import type { TouchChannel } from "@/features/sequences/LogTouchDialog";
import { ProspectSequence } from "@/features/sequences/ProspectSequence";

interface Props {
  prospect: ProspectDetail;
  now: Date;
  canCall: boolean;
  onLogCall: () => void;
  onCallStep: (taskId: string) => void;
  onTouchStep: (channel: TouchChannel, taskId: string, initial?: string) => void;
  /** Someone followed an old link to the Calls tab. */
  toCalls?: boolean;
}

/** Every way we've reached them: the sequence step by step, then the calls. */
export function OutreachTab({ prospect, now, canCall, onLogCall, onCallStep, onTouchStep, toCalls = false }: Props) {
  useEffect(() => {
    if (toCalls) document.getElementById("calls")?.scrollIntoView?.();
  }, [toCalls]);
  return (
    <div className="flex flex-col gap-6">
      <ProspectSequence prospect={prospect} now={now} onCallStep={onCallStep} onTouchStep={onTouchStep} />
      <StepDeliveries prospectId={prospect.id} now={now} />
      <section id="calls" className="flex flex-col gap-3">
        <h2 className="text-sm font-semibold text-fg">Calls</h2>
        <CallHistory
          prospectId={prospect.id}
          action={
            canCall ? (
              <Button size="sm" onClick={onLogCall}>
                Log a call
              </Button>
            ) : null
          }
        />
      </section>
    </div>
  );
}
