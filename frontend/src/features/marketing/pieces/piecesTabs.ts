import { useQuery } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";
import { useGetContentPieceCounts } from "@/shared/api/generated/content/content";
import type { PieceListRow, PieceStatus } from "../piecepage/piecesListApi";

/** The Review and publish page's five tabs: To review (what waits on ME, the default), Pending approval (in review, with someone else), Ready to publish (approved, with the publish actions: the Publish page's content), Published (posted) and All. `view` is the backend's own name for each (hand D); the page asks the server, it does not guess who a piece waits on. */
export type PieceTab = "review" | "pending" | "ready" | "published" | "all";
export const TABS: { key: PieceTab; label: string }[] = [{ key: "review", label: "To review" }, { key: "pending", label: "Pending approval" }, { key: "ready", label: "Ready to publish" }, { key: "published", label: "Published" }, { key: "all", label: "All" }];
export const tabOf = (value: string | null): PieceTab => (value === "pending" || value === "ready" || value === "published" || value === "all" ? value : "review");

/** Where a row opens, by what has to happen to it: an approved piece is ready to make live (the Ready to publish tab, its drawer open); anything else is read, edited, reviewed or approved on its page. */
export const rowTarget = (row: Pick<PieceListRow, "piece_id" | "status">): string => (row.status === "approved" ? `/marketing/pieces?tab=ready&piece=${row.piece_id}` : `/marketing/pieces/${row.piece_id}`);

export const useTabPieces = (tab: PieceTab, status: PieceStatus | "", channel: string) => {
  const params = new URLSearchParams();
  if (tab !== "all") params.set("view", tab);
  else if (status) params.set("status", status);
  if (channel) params.set("channel", channel);
  const qs = params.toString();
  return useQuery({
    queryKey: ["/api/v2/content-publish", "pieces", tab, status, channel],
    queryFn: () => apiFetch<{ rows: PieceListRow[]; channels: string[] }>(`/api/v2/content-publish/pieces${qs ? `?${qs}` : ""}`),
    retry: false, // a 403 means the list is not open to this person: said once
  });
};

/** The number on each tab, from the same queues as its rows (the counts endpoint gains `review`, `ready` and `published`; until the client is regenerated they are read through this type). */
export function useTabCounts(): Partial<Record<PieceTab, number>> {
  const counts = useGetContentPieceCounts({ query: { retry: false, staleTime: 15_000 } }).data as (Record<string, number> | undefined);
  return { review: counts?.review, pending: counts?.pending, ready: counts?.ready, published: counts?.published, all: counts?.all };
}
