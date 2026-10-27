import { useCallback } from "react";
import { useSearchParams } from "react-router-dom";

export const RANGES = [
  { value: "1w", label: "1W", days: 7, phrase: "in the last 7 days" },
  { value: "1m", label: "1M", days: 30, phrase: "in the last 30 days" },
  { value: "3m", label: "3M", days: 90, phrase: "in the last 90 days" },
  { value: "all", label: "All", days: 0, phrase: "to date" },
] as const;

export type Range = (typeof RANGES)[number];
const DEFAULT: Range = RANGES[1];

/** The page's range, kept in the URL (?range=3m) so a view can be shared. */
export function useMarketingRange() {
  const [params, setParams] = useSearchParams();
  const range = RANGES.find((option) => option.value === params.get("range")) ?? DEFAULT;
  const setRange = useCallback(
    (value: Range["value"]) =>
      setParams(
        (current) => {
          const next = new URLSearchParams(current);
          if (value === DEFAULT.value) next.delete("range");
          else next.set("range", value);
          return next;
        },
        { replace: true },
      ),
    [setParams],
  );
  return { range, setRange };
}
