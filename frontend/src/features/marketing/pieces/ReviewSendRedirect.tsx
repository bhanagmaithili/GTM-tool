import { Navigate, useSearchParams } from "react-router-dom";

import { useGetContentPiece } from "@/shared/api/generated/content/content";
import { Skeleton } from "@/shared/ui";

/** The old /marketing/review-send address (bells, emails and bookmarks made before the page went away): it is only a redirect, by the ACTION the piece needs. The tab says what the piece needs (To review, Pending approval with another reviewer, Ready to publish, Published) and the page opens the piece. No piece named: the Review tab of Pieces. */
export function targetFor(id: string | null, status?: string, canReview?: boolean): string {
  if (!id) return "/marketing/pieces?tab=review";
  const tab = status === "approved" ? "ready" : status === "posted" ? "published" : status === "in_review" && canReview === false ? "pending" : "review";
  return `/marketing/pieces?tab=${tab}&piece=${id}`; // the ONE link shape: the Review and publish page selects the tab and opens the piece
}

export default function ReviewSendRedirect() {
  const [params] = useSearchParams();
  const id = params.get("piece");
  const piece = useGetContentPiece(id ?? "", { query: { enabled: Boolean(id), retry: false } });
  if (id && piece.isLoading) return <div className="p-4 md:p-6"><Skeleton className="h-24 w-full" /></div>;
  return <Navigate replace to={targetFor(id, piece.data?.status, (piece.data as { can_review?: boolean } | undefined)?.can_review)} />;
}
