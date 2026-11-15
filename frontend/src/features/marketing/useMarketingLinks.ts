import { useLocation } from "react-router-dom";

import { workspaceOfRoot } from "@/shared/session/workspace";

/**
 * The Marketing dashboard and lead inbox serve Sales at /marketing-dashboard and /marketing-inbound and the Marketing
 * workspace at /marketing and /marketing/inbound. Links between them stay in the workspace they are opened from, and in
 * the Marketing workspace the pages only look: the server refuses writes made from there (W1), so write controls hide.
 */
export function useMarketingLinks() {
  const inWorkspace = workspaceOfRoot(useLocation().pathname) === "marketing";
  return inWorkspace
    ? { inWorkspace, readOnly: true, dashboard: "/marketing", inbound: "/marketing/inbound" }
    : { inWorkspace, readOnly: false, dashboard: "/marketing-dashboard", inbound: "/marketing-inbound" };
}
