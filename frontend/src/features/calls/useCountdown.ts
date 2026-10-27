import { useCallback, useEffect, useRef, useState } from "react";

/** A visible countdown that runs `onDone` at zero, unless it's cancelled or skipped ahead. */
export function useCountdown(onDone: () => void) {
  const [seconds, setSeconds] = useState<number | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const done = useRef(onDone);
  useEffect(() => {
    done.current = onDone;
  });
  useEffect(() => () => window.clearInterval(timer.current), []);

  const cancel = useCallback(() => {
    window.clearInterval(timer.current);
    setSeconds(null);
  }, []);

  const skip = useCallback(() => {
    cancel();
    done.current();
  }, [cancel]);

  const begin = useCallback(
    (from: number) => {
      window.clearInterval(timer.current);
      let left = from;
      setSeconds(left);
      timer.current = window.setInterval(() => {
        left -= 1;
        if (left > 0) setSeconds(left);
        else skip();
      }, 1000);
    },
    [skip],
  );

  return { seconds, begin, cancel, skip };
}
