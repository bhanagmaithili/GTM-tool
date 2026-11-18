import { useLocation } from "react-router-dom";

import { workspaceOfRoot } from "@/shared/session/workspace";

/**
 * The Marketing dashboard and lead inbox serve Sales at /marketing-dashboard and /marketing-inbound and the Marketing
 * workspace at /marketing and /marketing/inbound. Links between them stay in the workspace they are opened from, and in
 * the Marketing workspace the pages look at Sales' data: the server refuses writes to Sales' records from there (W1), so those controls hide. The lead inbox's own work (accept, reject, side, import) is the exception: it runs as Sales on the server and shows to approvers.
 */
export function useMarketingLinks() {
  const inWorkspace = workspaceOfRoot(useLocation().pathname) === "marketing";
  return inWorkspace
    ? { inWorkspace, readOnly: true, dashboard: "/marketing", inbound: "/marketing/inbound" }
    : { inWorkspace, readOnly: false, dashboard: "/marketing-dashboard", inbound: "/marketing-inbound" };
}
