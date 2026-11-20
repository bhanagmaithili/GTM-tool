import { ClipboardCheck, Plus, RefreshCw, Settings2 } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { getListContentPiecesQueryKey, useApproveContentPieceByLink, useGetContentPieceCounts, useListContentPieces, useRefreshContentPiecesPublishStatus } from "@/shared/api/generated/content/content";
import type { ListContentPiecesScope } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { formatRelative } from "@/shared/lib/format";
import { utc } from "./utcTime";
import { useMe } from "@/shared/session/me";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Segmented, Skeleton, Tag, toast } from "@/shared/ui";
import { ApprovalSettingsDialog } from "./ApprovalSettingsDialog";
import { NewPieceDialog } from "./NewPieceDialog";
import { PieceDetail } from "./PieceDetail";
import { CheckerTag } from "./CheckerPanel";
import { kindLabel, PUBLISH_STATE, STATUS } from "./pieces";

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
  const [settingsOpen, setSettingsOpen] = useState(false);
  const me = useMe();
  const queryClient = useQueryClient();
  const [params, setParams] = useSearchParams();
  const byLink = useApproveContentPieceByLink();
  const used = useRef(false);
  // An approval link (?approve=TOKEN): the approver signed in opens it, and it approves once.
  useEffect(() => {
    const token = params.get("approve");
    if (!token || used.current) return;
    used.current = true;
    byLink.mutateAsync({ data: { token } }).then(
      (piece) => {
        toast.success("Approved");
        setOpen(piece.id);
      },
      (error: unknown) => toast.error(error instanceof Error ? error.message : "That link didn't work"),
    );
    setParams((current) => { const next = new URLSearchParams(current); next.delete("approve"); return next; }, { replace: true });
  }, [params, setParams, byLink]);
  // A My day row (?piece=ID) opens that piece.
  const [focus, setFocus] = useState<string | null>(null);  // Take action from Sequences: the control to scroll to (?focus=)
  useEffect(() => {
    const id = params.get("piece");
    if (!id) return;
    setOpen(id);
    setFocus(params.get("focus"));
    setParams((current) => { const next = new URLSearchParams(current); next.delete("piece"); next.delete("focus"); return next; }, { replace: true });
  }, [params, setParams]);
  const pieces = useListContentPieces({ scope }, { query: { staleTime: MINUTE } });
  const counts = useGetContentPieceCounts({ query: { staleTime: MINUTE } });
  const team = useListTeamMembers({ query: { staleTime: 5 * MINUTE } });
  const refreshAll = useRefreshContentPiecesPublishStatus();
  const waiting = (pieces.data ?? []).some((piece) => piece.publish_state === "staged" || piece.publish_state === "edited");
  const refreshStatus = () =>
    refreshAll.mutateAsync().then(
      (done) => {
        toast.success(done.changed ? `Checked ${done.checked} on the website, ${done.changed} changed` : `Checked ${done.checked} on the website, nothing changed`);
        void queryClient.invalidateQueries({ queryKey: getListContentPiecesQueryKey() });
      },
      (error: unknown) => toast.error(error instanceof Error ? error.message : "The website check didn't go through"),
    );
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
        description="Posts, newsletters and pages waiting for a look. Approve, or send back with a note. A person makes an approved piece live."
        actions={
          <div className="flex gap-2">
            {waiting ? (
              <Button size="sm" disabled={refreshAll.isPending} onClick={() => void refreshStatus()}>
                <RefreshCw /> Refresh status
              </Button>
            ) : null}
            {me.data?.is_admin ? (
              <Button size="sm" onClick={() => setSettingsOpen(true)}>
                <Settings2 /> Approval settings
              </Button>
            ) : null}
            <Button size="sm" variant="primary" onClick={() => setAdding(true)}>
              <Plus /> New piece
            </Button>
          </div>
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
          <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-line bg-surface">
            {pieces.data.map((piece) => {
              const status = STATUS[piece.status] ?? { label: piece.status, color: "gray" as const };
              return (
                <li key={piece.id}>
                  <button type="button" onClick={() => setOpen(piece.id)} className="flex w-full flex-col gap-1 px-4 py-3 text-left hover:bg-surface-raised focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="font-medium">{piece.title}</span>
                      <Tag color={status.color}>{status.label}</Tag>
                      {piece.publish_state && PUBLISH_STATE[piece.publish_state] && piece.publish_state !== "live" ? <Tag color={PUBLISH_STATE[piece.publish_state].color}>{PUBLISH_STATE[piece.publish_state].label}</Tag> : null}
                      <CheckerTag piece={piece} />
                    </span>
                    <span className="text-sm text-fg-muted">
                      {kindLabel(piece.kind)}
                      {piece.channel ? ` · ${piece.channel}` : ""} · by {piece.author?.name ?? "someone"}
                      {piece.owner ? ` · waiting on ${piece.owner.name}` : ""} · {formatRelative(utc(piece.updated_at))}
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
      {settingsOpen ? <ApprovalSettingsDialog team={team.data} onClose={() => setSettingsOpen(false)} /> : null}
      {open ? <PieceDetail key={open} id={open} focus={focus} onClose={() => { setOpen(null); setFocus(null); }} /> : null}
    </Page>
  );
}

export default ReviewSendPage;
