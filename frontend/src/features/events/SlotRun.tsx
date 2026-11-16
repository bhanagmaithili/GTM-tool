import { useState, type ReactNode } from "react";

import { isApiError } from "@/shared/api/http";
import { Button, toast, type ButtonProps } from "@/shared/ui";
import { NOT_SET_UP, usePollForAnswer, useSlotReady } from "./slotHooks";

interface SlotButtonProps extends Omit<ButtonProps, "onClick" | "slot"> {
  /** The Studio slot this button calls, for example events.fit_score. */
  slot: string;
  /** Starts the run (the existing endpoint). It only stores or suggests. */
  run: () => Promise<unknown>;
  /** Refetch what the screen shows; called now and then while the answer is awaited. */
  refresh: () => unknown;
  children: ReactNode;
  note?: string;
}

/**
 * One slot's button. Off, with "Agent not set up" beside it, until the slot is on and has an agent ID. Pressing it asks the agent and nothing more:
 * the answer shows where the screen already shows suggestions, and a person decides what to do with it.
 */
export function SlotButton({ slot, run, refresh, children, note, variant = "secondary", size = "sm", disabled, ...rest }: SlotButtonProps) {
  const { ready, loaded, failed } = useSlotReady(slot);
  const [busy, setBusy] = useState(false);
  const { waiting, start } = usePollForAnswer(refresh);
  const reasonId = `slot-reason-${slot.replace(/\W/g, "-")}`;
  const reason = failed ? "Couldn't check the agent" : loaded && !ready ? NOT_SET_UP : null;
  const press = async () => {
    setBusy(true);
    try {
      await run();
      toast.success("Asked the agent. Its answer shows here when it is ready. Nothing changes by itself.");
      void refresh();
      start();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't start.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1" data-slot={slot}>
      <Button {...rest} variant={variant} size={size} className="whitespace-nowrap" loading={busy} disabled={disabled || !ready} aria-describedby={reason ? reasonId : undefined} onClick={() => void press()}>
        {children}
      </Button>
      {reason ? <span id={reasonId} className="min-w-0 text-xs text-fg-muted">{reason}</span> : null}
      {waiting && !reason ? <span role="status" className="min-w-0 text-xs text-fg-muted">{note ?? "Asked. Looking for the answer."}</span> : null}
    </div>
  );
}
