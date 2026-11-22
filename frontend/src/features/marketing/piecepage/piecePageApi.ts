import { useQuery } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";
import type { PackageView } from "../publish/publishApi";

/** The piece page's door (gtm/modules/content_publish/api.py), hand-typed until the generated client is regenerated on the assembled tip. The page's buttons use the existing content-piece calls, not this. */
export interface FlowStep {
  label: string;
  kind: string;
  person: string | null;
}

export const usePieceDoor = (pieceId: string) =>
  useQuery({
    queryKey: ["/api/v2/content-publish", pieceId, "page"],
    queryFn: () => apiFetch<{ open: boolean; needs_attention?: string | null; agent_note?: string | null; package?: PackageView | null; steps?: FlowStep[]; is_test?: boolean }>(`/api/v2/content-publish/${pieceId}/page`),
    retry: false,
  });
