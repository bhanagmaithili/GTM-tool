import { useCallback, useEffect, useRef, useState } from "react";

import { useGetEventSlotStatus } from "@/shared/api/generated/events/events";

/** The reason every slot button gives while its Studio agent is off or has no agent ID. */
export const NOT_SET_UP = "Agent not set up";
const POLL_MS = 6000;
const POLL_FOR_MS = 5 * 60 * 1000;

/** Whether one of the seven event agents is set up. Read-only: nothing here changes a slot. `loaded` is false until the answer is in. */
export function useSlotReady(slot: string): { ready: boolean; loaded: boolean; failed: boolean } {
  const { data, isError } = useGetEventSlotStatus();
  const found = data?.find((row) => row.slot === slot);
  return { ready: Boolean(found?.ready), loaded: data !== undefined, failed: isError };
}

/** After an agent is asked, look for its answer every few seconds for a while (the screen's own queries are refetched by `refresh`). Stops when the screen goes away. */
export function usePollForAnswer(refresh: () => unknown): { waiting: boolean; start: () => void } {
  const [waiting, setWaiting] = useState(false);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);
  const stopper = useRef<ReturnType<typeof setTimeout> | null>(null);
  const latest = useRef(refresh);
  latest.current = refresh;
  const stop = useCallback(() => {
    if (timer.current) clearInterval(timer.current);
    if (stopper.current) clearTimeout(stopper.current);
    timer.current = stopper.current = null;
    setWaiting(false);
  }, []);
  useEffect(() => stop, [stop]);
  const start = useCallback(() => {
    stop();
    setWaiting(true);
    timer.current = setInterval(() => void latest.current(), POLL_MS);
    stopper.current = setTimeout(stop, POLL_FOR_MS);
  }, [stop]);
  return { waiting, start };
}
