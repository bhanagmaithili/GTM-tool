// Why prospecting came back with no address, in words. Anything else just has none yet.
const REASONS: Record<string, string> = {
  not_found: "Not found by MoltSets",
  cut_off: "The lookup was cut off",
  unsupported_linkedin: "Their LinkedIn link can't be looked up",
  bad_li_link: "Their LinkedIn link can't be looked up",
  lookup_skip: "The lookup was skipped",
};

export const noEmailReason = (status: string | null | undefined) => REASONS[status ?? ""] ?? null;
