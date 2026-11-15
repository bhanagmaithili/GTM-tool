import { useEffect } from "react";

import { recordFeatureOpened } from "@/shared/api/generated/adoption/adoption";
import type { FeatureOpenedFeature } from "@/shared/api/generated/model";

// Most specific first: a record's own page before its list.
const ROUTES: [RegExp, FeatureOpenedFeature][] = [
  [/^\/my-day/, "my_day"],
  [/^\/accounts\/(find|review)(\/|$)/, "accounts"],
  [/^\/accounts\/[^/]+/, "account_page"],
  [/^\/accounts/, "accounts"],
  [/^\/prospects\/[^/]+/, "prospect_page"],
  [/^\/prospects/, "prospects"],
  [/^\/deals\/[^/]+/, "deal_page"],
  [/^\/deals/, "deals"],
  [/^\/meetings\/manage/, "meetings"],
  [/^\/meetings\/[^/]+/, "meeting_page"],
  [/^\/meetings/, "meetings"],
  [/^\/tasks/, "tasks"],
  [/^\/inbox/, "inbox"],
  [/^\/sequences/, "sequences"],
  [/^\/sales-analytics/, "analytics"],
  [/^\/sales-review/, "analytics"],
  [/^\/ownership-health/, "analytics"],
  [/^\/plan/, "plan"],
  [/^\/marketing-(inbound|dashboard)/, "marketing"],
  [/^\/data-room/, "data_room"],
  [/^\/settings/, "settings"],
];

/** The feature a page belongs to, or null for pages that aren't counted (redirects, login, the dialer). */
export function featureOf(pathname: string): FeatureOpenedFeature | null {
  return ROUTES.find(([pattern]) => pattern.test(pathname))?.[1] ?? null;
}

const sent = new Set<string>();

/** Tells the server which feature this page is, once a day per feature; the server counts each person once a day too. */
export function useFeatureUse(pathname: string) {
  useEffect(() => {
    const feature = featureOf(pathname);
    if (!feature) return;
    const key = `${new Date().toISOString().slice(0, 10)}:${feature}`;
    if (sent.has(key)) return;
    sent.add(key);
    // Best effort, tried once a day: a failure (or "view as", which is read-only) never reaches the person.
    recordFeatureOpened({ feature }).catch(() => undefined);
  }, [pathname]);
}
