import { useQueryClient } from "@tanstack/react-query";
import { lazy, Suspense, useState } from "react";
import { Link, useParams } from "react-router-dom";

import {
  getGetContentPieceCountsQueryKey,
  getGetContentPieceQueryKey,
  getListContentPiecesQueryKey,
  useApproveContentPiece,
  useChangeContentPiece,
  useCommentOnContentPiece,
  useGetContentPiece,
  useSendBackContentPiece,
  useSubmitContentPiece,
} from "@/shared/api/generated/content/content";
import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { useMe } from "@/shared/session/me";
import { Button, Dialog, EmptyState, ErrorState, Field, Page, PageHeader, Skeleton, Tag, Textarea, toast } from "@/shared/ui";
import { AcceptFail } from "../review/AcceptFail";
import { PlainDraft } from "../review/PlainDraft";
import { DraftTabs } from "../review/draft/DraftTabs";
import { parseDraft } from "../review/draft/parseDraft";
import { parseDoc } from "../review/draft/structured";
import { PieceFields } from "../pieces/PieceFields";
import { BriefCheckPanel } from "../review/BriefCheckPanel";
import { CheckerPanel } from "../review/CheckerPanel";
import { PieceHistory } from "../review/PieceHistory";
import { kindLabel, STATUS } from "../review/pieces";
import { stamp } from "../review/utcTime";
import { isNewFlowPiece } from "../pieces/newFlowFlag";
import { wantsRich } from "./wantsRich";
import { CrmImages } from "./CrmImages";
import { DocPage } from "./DocPage";
import { commentData, commentsOf, openCount, useResolveComment } from "./commentModel";
import { AccountPicker } from "./AccountPicker";
import { PersonPicker } from "./PersonPicker";
import { AgentNote } from "./AgentNote";
import { GapCard } from "./GapCard";
import { gapOf } from "./gap";
import { AssetLink } from "./AssetLink";
import { PackageBlock } from "../publish/PackageBlock";
import type { PackageView } from "../publish/publishApi";
import { PieceStepper } from "./PieceStepper";
import { PublishCard } from "./PublishCard";
import { NO_ASSET, assetStepOf, currentPerson, stepsOf } from "./steps";
import type { FlowStep } from "./piecePageApi";
import { usePieceDoor } from "./piecePageApi";

const BACK = "/marketing/content/pieces";
const PieceRichField = lazy(() => import("./PieceRichField")); // loaded only when a rich draft is opened
const PAGE_KINDS = ["page", "article", "comparison_page"]; // the kinds DraftTabs reads as a JSON page draft

/** The piece page (Phase 1, M-2.10): review and approval on one page. The owner's view edits and sends for review; the approver's view reads, comments, approves or sends back (a note is needed). Every button calls the existing approval endpoints; this page decides nothing. Opens only for a channel on the new flow. Nothing is posted from here. */
export default function PiecePage() {
  const { id = "" } = useParams();
  const door = usePieceDoor(id);
  const piece = useGetContentPiece(id, { query: { enabled: door.data?.open === true } });
  return (
    <Page>
      <div className="p-4 pb-0 md:px-6">
        <Link to={BACK} className="inline-flex items-center rounded-md border border-line px-3 py-1.5 text-sm font-medium hover:bg-surface-muted">← Back to Pieces</Link>
      </div>
      {door.isLoading || (door.data?.open && piece.isLoading) ? <div className="p-4 md:px-6"><Skeleton className="h-64 w-full" /></div> : door.isError || !door.data?.open ? (
        <div className="p-4 md:px-6"><EmptyState title="This piece opens in Review and send" description="Its channel isn't on the new piece page yet." /></div>
      ) : piece.isError || !piece.data ? (
        <div className="p-4 md:px-6"><ErrorState title="Couldn't open this piece" /></div>
      ) : <Body piece={piece.data} attention={door.data?.needs_attention ?? null} agentNote={door.data?.agent_note ?? null} pack={door.data?.package ?? null} flow={door.data?.steps ?? []} isTest={door.data?.is_test === true} />}
    </Page>
  );
}

function Body({ piece, attention, agentNote, pack, flow, isTest }: { piece: ContentPieceDetail; attention: string | null; agentNote: string | null; pack: PackageView | null; flow: FlowStep[]; isTest: boolean }) {
  const queryClient = useQueryClient();
  const [text, setText] = useState(piece.body);
  const [note, setNote] = useState("");
  const [editing, setEditing] = useState(piece.can_edit);
  const [confirming, setConfirming] = useState(false);
  const resolve = useResolveComment(piece.id);
  const comments = commentsOf(piece.events);
  const open = openCount(comments);
  const [asking, setAsking] = useState(false);
  const [blocked, setBlocked] = useState<string | null>(null);
  const change = useChangeContentPiece();
  const submit = useSubmitContentPiece();
  const approve = useApproveContentPiece();
  const back = useSendBackContentPiece();
  const comment = useCommentOnContentPiece();
  const busy = [change, submit, approve, back, comment].some((m) => m.isPending);
  const status = STATUS[piece.status] ?? { label: piece.status, color: "gray" as const };
  const empty = !text.trim();
  const checkerPending = !!piece.checker_applies && !piece.check_at && !piece.check_verdict;
  const failed = piece.check_verdict === "fail";
  const noNote = !note.trim();
  const needsAccount = piece.can_edit && (piece.kind === "case_study" || piece.chain.some((step) => step.role === "account_owner")); // the approval goes to the account owner: the piece must name the customer account first
  const needsPerson = piece.can_edit && (piece.kind === "founder_post" || piece.chain.some((step) => step.role === "byline")); // the approval goes to the person it is written for
  const noAccount = (needsAccount && !piece.account) || (needsPerson && !piece.byline);
  const me = useMe();
  const waitingOn = (piece as { waiting_on?: { name?: string } | null }).waiting_on?.name ?? (piece.waiting_on_author ? (piece.author?.name ?? "the author") : (currentPerson(stepsOf(piece, attention, flow)) ?? piece.owner?.name ?? null)); // a reviewer's comment is open: it is with the author
  const asAdmin = piece.can_review && !!me.data?.id && piece.approver?.id !== me.data.id; // the Approve button is only for the approver; an admin who is not the approver sees it labelled

  const assetStep = assetStepOf(flow);
  const noAsset = !!assetStep && !piece.link; // a warning at Send for review, never a block
  const currentStep = stepsOf(piece, attention, flow).find((step) => step.state === "current" || step.state === "attention");
  const run = async (action: () => Promise<unknown>, done: string | ((result: unknown) => string), clear = false): Promise<boolean> => {
    try {
      const result = await action();
      toast.success(typeof done === "function" ? done(result) : done);
      setBlocked(null);
      if (clear) setNote("");
      for (const key of [getGetContentPieceQueryKey(piece.id), getListContentPiecesQueryKey(), getGetContentPieceCountsQueryKey()]) void queryClient.invalidateQueries({ queryKey: key });
      return true;
    } catch (error) {
      const message = error instanceof Error ? error.message : "That didn't go through";
      setBlocked(message);
      toast.error(message);
      return false;
    }
  };
  const structured = !!(PAGE_KINDS.includes(piece.kind) ? parseDraft(text, piece.competitor ?? "") : parseDoc(text)); // a JSON draft (the agent's page or parts) is read as a page whatever the readable switch says; it stays stored as JSON
  const lock = piece.can_edit ? null : piece.status === "in_review" ? `Locked. In review: with ${waitingOn ?? "the reviewer"}.` : piece.status === "approved" ? "Locked. Approved." : piece.status === "posted" ? "Locked. Posted." : null;
  const sent = (result: unknown) => ((result as ContentPieceDetail | undefined)?.status === "approved" || !currentStep ? "Approved" : `${currentStep.label} approved. Final approval is still needed.`);
  const proceed = () => (failed ? setAsking(true) : void run(() => approve.mutateAsync({ pieceId: piece.id, data: (note.trim() ? { note: note.trim() } : {}) as never }), sent, true)); // the note goes with the approval and is cleared
  const save = () => change.mutateAsync({ pieceId: piece.id, data: { body: text } });

  return (
    <>
      <PageHeader title={piece.title} description={`${kindLabel(piece.kind)}${piece.channel ? ` · ${piece.channel}` : ""}`} />
      <div className="grid gap-6 p-4 md:px-6 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <div className="flex min-w-0 flex-col gap-4">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-fg-muted">
            <Tag color={status.color}>{status.label}</Tag>
            {isTest ? <Tag color="gray">Test</Tag> : null}
            <span>Drafted by {piece.author?.name ?? "someone"}</span>
            {waitingOn && piece.status !== "posted" ? <span>Waiting on {waitingOn}</span> : null}
          </div>
          {gapOf(piece) ? <GapCard gap={gapOf(piece)!} /> : null}
          {piece.accepted_fail ? <p className="text-sm text-fg-muted">Accepted with {piece.accepted_fail.count} Checker fail{piece.accepted_fail.count === 1 ? "" : "s"}: {piece.accepted_fail.reason}</p> : null}
          {needsPerson ? <PersonPicker piece={piece} busy={busy} save={(data) => void run(() => change.mutateAsync({ pieceId: piece.id, data }), "Saved")} /> : null}
          {needsAccount ? <AccountPicker piece={piece} busy={busy} save={(data) => void run(() => change.mutateAsync({ pieceId: piece.id, data }), "Saved")} /> : null}
          {assetStep ? <AssetLink key={piece.link ?? ""} piece={piece} step={assetStep} busy={busy} save={(link) => void run(() => change.mutateAsync({ pieceId: piece.id, data: { link } }), link ? "Asset link saved" : "Asset link removed")} /> : null}
          <Field label="Draft" hint={lock ?? undefined}>
            <CrmImages pieceId={piece.id}><DocPage comments={comments} editing={piece.can_edit && editing} canComment={piece.can_review || piece.status === "in_review" || piece.status === "sent_back"} busy={busy || resolve.isPending}
              onSend={(words, anchor) => run(() => comment.mutateAsync({ pieceId: piece.id, data: commentData(words, anchor) }), "Comment added")} onResolve={(id) => void run(() => resolve.mutateAsync(id), "Resolved")}>
              {piece.can_edit && editing ? (
                structured ? <DraftTabs kind={piece.kind} value={text} onChange={setText} canEdit rich={isNewFlowPiece(piece)} factNames={piece.fact_names} rival={piece.competitor} />
                : wantsRich(piece) ? <Suspense fallback={<Skeleton className="h-40 w-full" />}><PieceRichField pieceId={piece.id} label="Draft" value={text} onChange={setText} marks={{ items: comments.filter((c) => !c.resolved && c.quote).map((c) => ({ id: c.id, quote: c.quote!, prefix: c.prefix, suffix: c.suffix })), active: null }} /></Suspense>
                : <Textarea aria-label="Draft" rows={16} value={text} onChange={(event) => setText(event.target.value)} />
              ) : structured ? <DraftTabs kind={piece.kind} value={text} onChange={setText} canEdit={false} factNames={piece.fact_names} rival={piece.competitor} /> : <PlainDraft text={text} />}
            </DocPage></CrmImages>
          </Field>
          {piece.can_edit && !editing ? <div><Button onClick={() => setEditing(true)}>Edit</Button></div> : null}
          <div className="sticky bottom-0 z-10 flex flex-wrap items-center gap-2 border-t border-line bg-surface py-2">
            {piece.can_edit && editing ? <span className="text-xs text-fg-muted" role="status">{text === piece.body ? "Saved" : "Unsaved changes"}</span> : null}
            {piece.can_edit && editing ? <Button disabled={busy || empty || text === piece.body} onClick={() => void run(save, "Draft saved").then((ok) => ok && setEditing(false))}>Save draft</Button> : null}
            {piece.can_submit ? (
              <Button variant="primary" disabled={busy || empty || checkerPending || noAccount} onClick={() => void run(async () => { if (text !== piece.body) await save(); await submit.mutateAsync({ pieceId: piece.id }); }, noAsset ? "Sent for review without an asset link" : "Sent for review")}>Send for review</Button>
            ) : null}
            {piece.can_edit && !piece.can_submit ? <span className="self-center text-sm text-fg-muted">Pick an approver to send it for review.</span> : null}
            {piece.can_submit && noAsset ? <span className="self-center text-sm text-warning">{NO_ASSET}. You can still send it for review.</span> : null}
            {piece.can_submit && noAccount ? <span className="self-center text-sm text-fg-muted">Send for review needs {needsPerson ? "the person it is for" : "the customer account"}: pick one above.</span> : null}
            {piece.can_submit && checkerPending ? <span className="self-center text-sm text-fg-muted">Send for review waits for the Checker to read the draft.</span> : null}
          </div>
          <PieceFields piece={piece} busy={busy} save={(data) => void run(() => change.mutateAsync({ pieceId: piece.id, data }), "Saved")} />
          <CheckerPanel piece={piece} />
          <BriefCheckPanel piece={piece} />
          {piece.can_review ? (
            <Field label="Your note (needed to send it back; sent with your approval if you write one)">
              <Textarea rows={3} value={note} onChange={(event) => setNote(event.target.value)} />
            </Field>
          ) : null}
          {piece.can_review ? (
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" disabled={busy} onClick={() => (open > 0 ? setConfirming(true) : proceed())}>{asAdmin ? "Approving as admin" : "Approve"}</Button>
              <Button disabled={busy || noNote} onClick={() => void run(() => back.mutateAsync({ pieceId: piece.id, data: { body: note.trim() } }), "Sent back to the author", true)}>Send back</Button>
            </div>
          ) : null}
          <Dialog open={confirming} onOpenChange={setConfirming} title="Approve with open comments?" description={`${open} comment${open === 1 ? " is" : "s are"} still open: approve anyway?`}
            footer={<><Button onClick={() => setConfirming(false)}>Not yet</Button><Button variant="primary" onClick={() => { setConfirming(false); proceed(); }}>Approve anyway</Button></>}><p className="text-sm text-fg-muted">The comments stay on the piece.</p></Dialog>
          {piece.status === "approved" || piece.status === "posted" ? <PublishCard pieceId={piece.id} /> : null}
          {piece.status === "posted" ? <p className="text-sm text-fg-muted">Posted{piece.posted_at ? ` ${stamp(piece.posted_at)}` : ""}{piece.posted_url ? ` at ${piece.posted_url}` : ""}.</p> : null}
          {asking ? (
            <AcceptFail busy={busy} onCancel={() => setAsking(false)} onApprove={(reason) => { setAsking(false); void run(() => approve.mutateAsync({ pieceId: piece.id, data: { reason } }), "Approved"); }} />
          ) : null}
          {blocked ? <p role="alert" className="rounded-md border border-danger px-3 py-2 text-sm text-danger">{blocked}</p> : null}
          <PieceHistory events={piece.events} />
        </div>
        <aside aria-label="Steps" className="lg:pt-1">
          <PieceStepper piece={piece} attention={attention} flow={flow} />
          {pack ? <div className="mt-3"><PackageBlock pack={pack} /></div> : null}
          <AgentNote piece={piece} note={agentNote} onSaved={() => { for (const key of [getGetContentPieceQueryKey(piece.id), ["/api/v2/content-publish", piece.id, "page"]]) void queryClient.invalidateQueries({ queryKey: key }); }} />
        </aside>
      </div>
    </>
  );
}
