import { useQuery } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** The Pieces list's call (gtm/modules/content_publish/api.py), hand-typed until the generated client is regenerated on the assembled tip. Read only. */
export type PieceStatus = "draft" | "in_review" | "sent_back" | "approved" | "posted";

export interface PieceListRow {
  piece_id: string;
  title: string;
  is_test?: boolean;
  kind: string;
  channel: string | null;
  status: PieceStatus;
  waiting_on: string | null;
  waiting_on_id: string | null;
  author: string | null;
  updated_at: string;
}

export const usePiecesList = (status: PieceStatus | "", channel: string) => {
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  if (channel) params.set("channel", channel);
  const qs = params.toString();
  return useQuery({
    queryKey: ["/api/v2/content-publish", "pieces", status, channel],
    queryFn: () => apiFetch<{ rows: PieceListRow[]; channels: string[] }>(`/api/v2/content-publish/pieces${qs ? `?${qs}` : ""}`),
    retry: false, // a 403 means the list is not open to this person: said once
  });
};
