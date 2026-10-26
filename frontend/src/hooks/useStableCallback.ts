import { useCallback, useLayoutEffect, useRef } from "react";

/**
 * A function whose identity never changes but always runs the latest `fn`.
 *
 * For event-handler props passed to memo() components (the deal drawer):
 * an inline closure is a new prop every render, which defeats memo and
 * re-renders the whole drawer on every board refresh or keystroke in the
 * page behind it. Not for use during render — the ref updates in a layout
 * effect, so it reflects the latest committed `fn`.
 */
export function useStableCallback<Args extends unknown[], Result>(
  fn: (...args: Args) => Result,
): (...args: Args) => Result {
  const ref = useRef(fn);
  useLayoutEffect(() => {
    ref.current = fn;
  });
  return useCallback((...args: Args) => ref.current(...args), []);
}
