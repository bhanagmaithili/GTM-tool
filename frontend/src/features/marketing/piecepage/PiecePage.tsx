import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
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
import { Button, EmptyState, ErrorState, Field, Input, Page, PageHeader, Skeleton, Tag, Textarea, toast } from "@/shared/ui";
import { AcceptFail } from "../review/AcceptFail";
import { CheckerPanel } from "../review/CheckerPanel";
import { PieceHistory } from "../review/PieceHistory";
import { kindLabel, STATUS } from "../review/pieces";
import { useMarkPosted } from "../publish/publishApi";
import { stamp } from "../review/utcTime";
import { AccountPicker } from "./AccountPicker";
import { PersonPicker } from "./PersonPicker";
import { AgentNote } from "./AgentNote";
import { GapCard } from "./GapCard";
import { gapOf } from "./gap";
import { AssetLink } from "./AssetLink";
import { PackageBlock } from "../publish/PackageBlock";
import type { PackageView } from "../publish/publishApi";
import { PieceStepper } from "./PieceStepper";
import { NO_ASSET, assetStepOf, currentPerson, stepsOf } from "./steps";
import type { FlowStep } from "./piecePageApi";
import { usePieceDoor } from "./piecePageApi";

const BACK = "/marketing/content/pieces";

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
  const waitingOn = currentPerson(stepsOf(piece, attention, flow)) ?? piece.owner?.name ?? null;
  const asAdmin = piece.can_review && !!me.data?.id && piece.approver?.id !== me.data.id; // the Approve button is only for the approver; an admin who is not the approver sees it labelled
  const markPosted = useMarkPosted();
  const [address, setAddress] = useState("");

  const assetStep = assetStepOf(flow);
  const noAsset = !!assetStep && !piece.link; // a warning at Send for review, never a block
  const currentStep = stepsOf(piece, attention, flow).find((step) => step.state === "current" || step.state === "attention");
  const run = async (action: () => Promise<unknown>, done: string | ((result: unknown) => string), clear = false) => {
    try {
      const result = await action();
      toast.success(typeof done === "function" ? done(result) : done);
      setBlocked(null);
      if (clear) setNote("");
      for (const key of [getGetContentPieceQueryKey(piece.id), getListContentPiecesQueryKey(), getGetContentPieceCountsQueryKey()]) void queryClient.invalidateQueries({ queryKey: key });
    } catch (error) {
      const message = error instanceof Error ? error.message : "That didn't go through";
      setBlocked(message);
      toast.error(message);
    }
  };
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
          <Field label="Draft">
            <Textarea rows={16} value={text} readOnly={!piece.can_edit} className={piece.can_edit ? undefined : "resize-none bg-surface-raised"} onChange={(event) => setText(event.target.value)} />
          </Field>
          <div className="flex flex-wrap gap-2">
            {piece.can_edit ? <Button disabled={busy || empty || text === piece.body} onClick={() => void run(save, "Draft saved")}>Save draft</Button> : null}
            {piece.can_submit ? (
              <Button variant="primary" disabled={busy || empty || checkerPending || noAccount} onClick={() => void run(async () => { if (text !== piece.body) await save(); await submit.mutateAsync({ pieceId: piece.id }); }, noAsset ? "Sent for review without an asset link" : "Sent for review")}>Send for review</Button>
            ) : null}
            {piece.can_edit && !piece.can_submit ? <span className="self-center text-sm text-fg-muted">Pick an approver to send it for review.</span> : null}
            {piece.can_submit && noAsset ? <span className="self-center text-sm text-warning">{NO_ASSET}. You can still send it for review.</span> : null}
            {piece.can_submit && noAccount ? <span className="self-center text-sm text-fg-muted">Send for review needs {needsPerson ? "the person it is for" : "the customer account"}: pick one above.</span> : null}
            {piece.can_submit && checkerPending ? <span className="self-center text-sm text-fg-muted">Send for review waits for the Checker to read the draft.</span> : null}
          </div>
          <CheckerPanel piece={piece} />
          {piece.can_review || piece.status === "in_review" || piece.status === "sent_back" ? (
            <Field label={piece.can_review ? "Your note (needed to send it back)" : "Add a comment"}>
              <Textarea rows={3} value={note} onChange={(event) => setNote(event.target.value)} />
            </Field>
          ) : null}
          <div className="flex flex-wrap gap-2">
            {piece.can_review ? (
              <>
                <Button variant="primary" disabled={busy} onClick={() => (failed ? setAsking(true) : void run(() => approve.mutateAsync({ pieceId: piece.id, data: {} }), (result) => ((result as ContentPieceDetail | undefined)?.status === "approved" || !currentStep ? "Approved" : `${currentStep.label} approved. Final approval is still needed.`)))}>{asAdmin ? "Approving as admin" : "Approve"}</Button>
                <Button disabled={busy || noNote} onClick={() => void run(() => back.mutateAsync({ pieceId: piece.id, data: { body: note.trim() } }), "Sent back to the author", true)}>Send back</Button>
              </>
            ) : null}
            {piece.can_review || piece.status === "in_review" || piece.status === "sent_back" ? (
              <Button disabled={busy || noNote} onClick={() => void run(() => comment.mutateAsync({ pieceId: piece.id, data: { body: note.trim() } }), "Comment added", true)}>Comment</Button>
            ) : null}
          </div>
          {piece.status === "approved" && piece.can_post ? (
            <section aria-label="Mark as posted" className="flex flex-col gap-2 rounded-md border border-line-subtle p-3">
              <Field label="Post address" hint="Required. Where you posted it by hand. A test address is fine. Nothing is posted or sent from here."><Input value={address} onChange={(event) => setAddress(event.target.value)} placeholder="https://…" /></Field>
              <div><Button variant="primary" disabled={busy || markPosted.isPending || !address.trim()} onClick={() => void run(() => markPosted.mutateAsync({ pieceId: piece.id, url: address.trim() }), "Marked as posted")}>Mark as posted</Button></div>
            </section>
          ) : null}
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
