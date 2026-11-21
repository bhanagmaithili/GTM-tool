import { useQuery } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** The piece page's door (gtm/modules/content_publish/api.py), hand-typed until the generated client is regenerated on the assembled tip. The page's buttons use the existing content-piece calls, not this. */
export const usePieceDoor = (pieceId: string) =>
  useQuery({
    queryKey: ["/api/v2/content-publish", pieceId, "page"],
    queryFn: () => apiFetch<{ open: boolean; needs_attention?: string | null }>(`/api/v2/content-publish/${pieceId}/page`),
    retry: false,
  });
