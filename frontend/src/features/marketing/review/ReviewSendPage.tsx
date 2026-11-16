import { ClipboardCheck, Plus } from "lucide-react";
import { useState } from "react";

import { useGetContentPieceCounts, useListContentPieces } from "@/shared/api/generated/content/content";
import type { ListContentPiecesScope } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { formatRelative } from "@/shared/lib/format";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Segmented, Skeleton, Tag } from "@/shared/ui";
import { NewPieceDialog } from "./NewPieceDialog";
import { PieceDetail } from "./PieceDetail";
import { kindLabel, STATUS } from "./pieces";

const MINUTE = 60_000;
const SCOPES: { value: ListContentPiecesScope; label: string }[] = [
  { value: "mine", label: "Waiting on me" },
  { value: "approving", label: "To approve" },
  { value: "authored", label: "My drafts" },
  { value: "all", label: "All" },
];

/** Marketing's Review and send: content pieces (posts, newsletters, pages, ad copy) drafted, reviewed, sent back or approved. Nothing is posted from here. */
export function ReviewSendPage() {
  const [scope, setScope] = useState<ListContentPiecesScope>("mine");
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const pieces = useListContentPieces({ scope }, { query: { staleTime: MINUTE } });
  const counts = useGetContentPieceCounts({ query: { staleTime: MINUTE } });
  const team = useListTeamMembers({ query: { staleTime: 5 * MINUTE } });
  const options = SCOPES.map((item) => ({ ...item, label: item.value === "mine" && counts.data?.waiting_on_me ? `${item.label} (${counts.data.waiting_on_me})` : item.value === "approving" && counts.data?.approving ? `${item.label} (${counts.data.approving})` : item.label }));

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <ClipboardCheck />
          </IconMark>
        }
        title="Review & send"
        description="Posts, newsletters and pages waiting for a look. Approve, or send back with a note; people post them by hand."
        actions={
          <Button size="sm" variant="primary" onClick={() => setAdding(true)}>
            <Plus /> New piece
          </Button>
        }
      />
      <div className="flex flex-col gap-4 px-4 py-5 md:px-6">
        <Segmented label="Show" options={options} value={scope} onChange={setScope} className="self-start" />
        {pieces.isLoading ? (
          <Skeleton className="h-48" />
        ) : pieces.error || !pieces.data ? (
          <ErrorState title="Couldn't load the pieces" />
        ) : pieces.data.length === 0 ? (
          <EmptyState title="Nothing here" description={scope === "mine" ? "Nothing is waiting on you. Start a piece with New piece." : "No pieces to show."} />
        ) : (
          <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-border bg-surface">
            {pieces.data.map((piece) => {
              const status = STATUS[piece.status] ?? { label: piece.status, color: "gray" as const };
              return (
                <li key={piece.id}>
                  <button type="button" onClick={() => setOpen(piece.id)} className="flex w-full flex-col gap-1 px-4 py-3 text-left hover:bg-surface-raised focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="font-medium">{piece.title}</span>
                      <Tag color={status.color}>{status.label}</Tag>
                    </span>
                    <span className="text-sm text-fg-muted">
                      {kindLabel(piece.kind)}
                      {piece.channel ? ` · ${piece.channel}` : ""} · by {piece.author?.name ?? "someone"}
                      {piece.owner ? ` · waiting on ${piece.owner.name}` : ""} · {formatRelative(piece.updated_at)}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>
      {adding ? (
        <NewPieceDialog
          team={team.data}
          onClose={() => setAdding(false)}
          onMade={(id) => {
            setAdding(false);
            setScope("authored");
            setOpen(id);
          }}
        />
      ) : null}
      {open ? <PieceDetail id={open} onClose={() => setOpen(null)} /> : null}
    </Page>
  );
}

export default ReviewSendPage;
