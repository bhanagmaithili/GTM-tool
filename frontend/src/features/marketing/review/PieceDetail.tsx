import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  getGetContentPieceQueryKey,
  getListContentPiecesQueryKey,
  getGetContentPieceCountsQueryKey,
  useApproveContentPiece,
  useGetContentApprovalSettings,
  useMakeContentApprovalLink,
  useChangeContentPiece,
  useCommentOnContentPiece,
  useGetContentPiece,
  useSendBackContentPiece,
  useSubmitContentPiece,
} from "@/shared/api/generated/content/content";
import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { useMe } from "@/shared/session/me";
import { Button, Dialog, ErrorState, Field, Skeleton, Tag, Textarea, toast } from "@/shared/ui";
import { isNewFlowPiece } from "@/features/marketing/pieces/newFlowFlag";
import { PieceFields } from "@/features/marketing/pieces/PieceFields";
import { DraftTabs } from "./draft/DraftTabs";
import { originalOf } from "./draft/parseDraft";
import { PieceByline } from "./PieceByline";
import { PieceClaims } from "./PieceClaims";
import { PieceCompetitor } from "./PieceCompetitor";
import { ResearchNotes } from "./ResearchNotes";
import { SearchEvidence } from "./SearchEvidence";
import { PieceLinks } from "./PieceLinks";
import { MeasureCard } from "./MeasureCard";
import { BriefCheckPanel } from "./BriefCheckPanel";
import { CheckerPanel } from "./CheckerPanel";
import { FindingPanel } from "./FindingPanel";
import { FaqPanel } from "./FaqPanel";
import { StageNote, webLink } from "./StageNote";
import { FinalFileLink } from "./FinalFileLink";
import { HandPost } from "../toolpublish/HandPost";
import { PostPanel } from "./PostPanel";
import { StagingLink } from "./StagingLink";
import { DraftItNow } from "./DraftItNow";
import { PackageAgainButton } from "../sequences/PackageAgainButton";
import { ToolPublishPanel } from "../toolpublish/ToolPublishPanel";
import { ChainProgress } from "./ChainProgress";
import { type CostLine, RunCost } from "./RunCost";
import { useFocusControl } from "./focusControl";
import { kindLabel, STATUS } from "./pieces";
import { AcceptFail } from "./AcceptFail";
import { sendBackNote } from "./checkerNote";
import { EmptyDraft } from "./EmptyDraft";
import { PieceHistory } from "./PieceHistory";
import { PlainDraft } from "./PlainDraft";
import { isWords } from "./plainWords";

/** One piece: its draft (editable while it is a draft or sent back), the buttons its status allows you, and its comments and history. */
export function PieceDetail({ id, onClose, focus }: { id: string; onClose: () => void; focus?: string | null }) {
  const piece = useGetContentPiece(id);
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} side="right" title={piece.data?.title ?? "Piece"} description={piece.data ? `${kindLabel(piece.data.kind)}${piece.data.channel ? ` · ${piece.data.channel}` : ""}` : undefined}>
      {piece.isLoading ? <Skeleton className="h-64" /> : piece.error || !piece.data ? <ErrorState title="Couldn't open this piece" /> : <Body piece={piece.data} focus={focus} />}
    </Dialog>
  );
}

function Body({ piece, focus }: { piece: ContentPieceDetail; focus?: string | null }) {
  useFocusControl(focus);
  const queryClient = useQueryClient();
  const [text, setText] = useState(piece.body);
  const [note, setNote] = useState(() => sendBackNote(piece));
  const [asking, setAsking] = useState<"approve" | "open" | null>(null);
  const [blocked, setBlocked] = useState<string | null>(null);
  const change = useChangeContentPiece();
  const submit = useSubmitContentPiece();
  const approve = useApproveContentPiece();
  const back = useSendBackContentPiece();
  const comment = useCommentOnContentPiece();
  const makeLink = useMakeContentApprovalLink();
  const links = useGetContentApprovalSettings();
  const me = useMe();
  const busy = [change, submit, approve, back, comment, makeLink].some((m) => m.isPending);
  const status = STATUS[piece.status] ?? { label: piece.status, color: "gray" as const };

  const refresh = () => {
    for (const key of [getGetContentPieceQueryKey(piece.id), getListContentPiecesQueryKey(), getGetContentPieceCountsQueryKey()]) void queryClient.invalidateQueries({ queryKey: key });
  };
  const run = async (action: () => Promise<unknown>, done: string, clear = false) => {
    try {
      await action();
      toast.success(done);
      setBlocked(null);
      if (clear) setNote("");
      refresh();
    } catch (error) {
      const message = error instanceof Error ? error.message : "That didn't go through";
      setBlocked(message);
      toast.error(message);
    }
  };
  const save = () => change.mutateAsync({ pieceId: piece.id, data: { body: text } });
  const needsNote = !note.trim();
  const mayMakeLink = !!links.data?.email_link_approval && piece.status === "in_review" && (piece.can_review || piece.author?.id === me.data?.id || !!me.data?.is_admin);
  const empty = !text.trim();
  const checkerPending = !!piece.checker_applies && !piece.check_at && !piece.check_verdict;
  const failed = piece.check_verdict === "fail";
  const approveAndOpen = async (reason?: string) => {
    await approve.mutateAsync({ pieceId: piece.id, data: reason ? { reason } : {} });
    if (webLink(piece.link)) window.open(webLink(piece.link) as string, "_blank", "noopener,noreferrer");
  };
  const copyLink = async () => {
    const made = await makeLink.mutateAsync({ pieceId: piece.id });
    await navigator.clipboard.writeText(`${window.location.origin}${made.url}`);
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-fg-muted">
        <Tag color={status.color}>{status.label}</Tag>
        <span>Drafted by {piece.author?.name ?? "someone"}</span>
        {piece.owner ? <span>Waiting on {piece.owner.name}</span> : null}
      </div>
      {piece.accepted_fail ? <p className="text-sm text-fg-muted">Accepted with {piece.accepted_fail.count} Checker fail{piece.accepted_fail.count === 1 ? "" : "s"}: {piece.accepted_fail.reason}{piece.accepted_fail.by ? ` (${piece.accepted_fail.by.name})` : ""}</p> : null}
      <ChainProgress steps={piece.chain} authorId={piece.author?.id} />
      <StageNote piece={piece} />
      <RunCost lines={(piece as { run_cost?: CostLine[] }).run_cost} />
      <div data-focus="final-file">
  <FinalFileLink piece={piece} busy={busy} save={(data) => void run(() => change.mutateAsync({ pieceId: piece.id, data }), "Saved")} />
      </div>
      {webLink(piece.link) && !(piece.kind === "video" && (piece.stage ?? 1) >= 2) ? (
        <a className="text-sm text-brand underline" href={webLink(piece.link) as string} target="_blank" rel="noreferrer">
          Open the draft link
        </a>
      ) : null}
      <PieceLinks piece={piece} busy={busy} save={(data) => void run(() => change.mutateAsync({ pieceId: piece.id, data }), "Saved")} />
      <PieceCompetitor piece={piece} busy={busy} save={(data) => void run(() => change.mutateAsync({ pieceId: piece.id, data }), "Saved")} />
      <PieceByline piece={piece} busy={busy} save={(data) => void run(() => change.mutateAsync({ pieceId: piece.id, data }), "Saved")} />
      <PieceFields piece={piece} busy={busy} save={(data) => void run(() => change.mutateAsync({ pieceId: piece.id, data }), "Saved")} />
      <div data-focus="research-notes">
  <ResearchNotes piece={piece} busy={busy} save={(data) => void run(() => change.mutateAsync({ pieceId: piece.id, data }), "Saved")} />
      </div>
      <SearchEvidence piece={piece} busy={busy} save={(data) => void run(() => change.mutateAsync({ pieceId: piece.id, data }), "Saved")} />
      <PieceClaims piece={piece} busy={busy} save={(data) => void run(() => change.mutateAsync({ pieceId: piece.id, data }), "Saved")} />
      {empty ? <EmptyDraft taskId={piece.theme_task_id} note={piece.empty_note} /> : null}
      {empty && piece.run_actions?.can_draft_now ? (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <DraftItNow runId={piece.run_actions.run_id} pieceId={piece.id} />
          <span className="text-fg-muted">Or write it yourself below.</span>
        </div>
      ) : null}
      <div data-focus="edit">
      <Field label="Draft">
        {piece.readable ? (
          <DraftTabs kind={piece.kind} value={text} onChange={setText} canEdit={piece.can_edit} original={originalOf(piece.events)} highlights={(piece.check_issues ?? []).map((issue) => issue.excerpt ?? "")} factNames={piece.fact_names} rival={piece.competitor} rich={isNewFlowPiece(piece)} />
        ) : !piece.can_edit && isWords(text) ? (
          <PlainDraft text={text} />
        ) : (
          <Textarea rows={10} value={text} readOnly={!piece.can_edit} className={piece.can_edit ? undefined : "resize-none bg-surface-raised"} onChange={(event) => setText(event.target.value)} />
        )}
      </Field>
      </div>
      <div className="flex flex-wrap gap-2" data-focus="send-for-review">
        {piece.can_edit ? (
          <Button disabled={busy || empty || text === piece.body} onClick={() => void run(save, "Draft saved")}>
            Save draft
          </Button>
        ) : null}
        {piece.can_submit ? (
          <Button variant="primary" disabled={busy || empty || checkerPending} onClick={() => void run(async () => { if (text !== piece.body) await save(); await submit.mutateAsync({ pieceId: piece.id }); }, "Sent for review")}>
            Send for review
          </Button>
        ) : null}
        {piece.can_edit && !piece.can_submit ? <span className="self-center text-sm text-fg-muted">Pick an approver to send it for review.</span> : null}
        {piece.can_submit && (empty || checkerPending) ? <span className="self-center text-sm text-fg-muted">{empty ? "Send for review needs a draft." : "Send for review waits for the Checker to read the draft."}</span> : null}
      </div>
      <FindingPanel piece={piece} />
      <CheckerPanel piece={piece} />
      <BriefCheckPanel piece={piece} />
      {piece.can_review || piece.status === "in_review" || piece.status === "sent_back" || piece.status === "approved" ? (
        <Field label={piece.can_review ? "Your note (needed to send it back)" : "Add a comment"}>
          <Textarea rows={3} value={note} onChange={(event) => setNote(event.target.value)} />
        </Field>
      ) : null}
      <div className="flex flex-wrap gap-2" data-focus="approve">
        {piece.can_review ? (
          <>
            <Button variant="primary" disabled={busy} onClick={() => (failed ? setAsking("approve") : void run(() => approve.mutateAsync({ pieceId: piece.id, data: {} }), "Approved"))}>
              Approve
            </Button>
            {webLink(piece.link) ? (
              <Button variant="primary" disabled={busy} onClick={() => (failed ? setAsking("open") : void run(() => approveAndOpen(), "Approved. The draft link is open"))}>
                Approve and open
              </Button>
            ) : null}
            <Button disabled={busy || needsNote} onClick={() => void run(() => back.mutateAsync({ pieceId: piece.id, data: { body: note.trim() } }), "Sent back", true)}>
              Send back
            </Button>
          </>
        ) : null}
        {mayMakeLink ? (
          <Button disabled={busy} onClick={() => void run(copyLink, "Approval link copied. It works once, for the approver, signed in")}>
            Copy approval link
          </Button>
        ) : null}
        <Button disabled={busy || needsNote} onClick={() => void run(() => comment.mutateAsync({ pieceId: piece.id, data: { body: note.trim() } }), "Comment added", true)}>
          Comment
        </Button>
      </div>
      {asking ? (
        <AcceptFail
          busy={busy}
          onCancel={() => setAsking(null)}
          onApprove={(reason) => {
            const kind = asking;
            setAsking(null);
            void run(() => (kind === "open" ? approveAndOpen(reason) : approve.mutateAsync({ pieceId: piece.id, data: { reason } })), kind === "open" ? "Approved. The draft link is open" : "Approved");
          }}
        />
      ) : null}
      {blocked ? (
        <p role="alert" className="rounded-md border border-danger px-3 py-2 text-sm text-danger">
          {blocked}
        </p>
      ) : null}
      <FaqPanel piece={piece} />
      <div className="flex flex-col gap-3" data-focus="publish">
        {piece.run_actions?.can_package_again ? (
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="text-fg-muted">Packaging failed.</span>
            <PackageAgainButton run={{ id: piece.run_actions.run_id, piece_status: piece.status }} onSaved={refresh} />
          </div>
        ) : null}
        <HandPost piece={piece} />
        <PostPanel piece={piece} busy={busy} run={run} />
        <StagingLink piece={piece} />
        {piece.status === "approved" || piece.status === "posted" ? <ToolPublishPanel piece={piece} /> : null}
      </div>
      {piece.status === "posted" ? <MeasureCard pieceId={piece.id} how={piece.posted_how} /> : null}
      <PieceHistory events={piece.events} />
    </div>
  );
}
