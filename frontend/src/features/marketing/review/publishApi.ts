import { useMutation } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";
import type { ContentPieceDetail } from "@/shared/api/generated/model";

/** Send to website (POST /content-pieces/{id}/publish, gtm/modules/content/publish_api.py): hand-typed until the generated client is regenerated. It puts the approved text on the website STAGING area; nothing goes live from the CRM. */
export const useSendContentPieceToWebsite = () =>
  useMutation({ mutationFn: ({ pieceId }: { pieceId: string }) => apiFetch<ContentPieceDetail>(`/api/v2/content-pieces/${pieceId}/publish`, { method: "POST" }) });

/** The fields P2 added to the piece's publish block (not in the generated type yet). */
export interface PublishExtras {
  can_send?: boolean;
  blocked?: string[];
  /** The claims and website audits' answer about a staged page (G10): assured, blocked, unchecked, or none (not a staged page). */
  gate?: "assured" | "blocked" | "unchecked" | "none";
  gate_reason?: string | null;
}
