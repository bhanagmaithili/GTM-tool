import { useRefreshContentPiecePublishStatus } from "@/shared/api/generated/content/content";
import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { formatDateTime } from "@/shared/lib/format";
import { utc } from "./utcTime";
import { Button, Tag } from "@/shared/ui";
import { PUBLISH_STATE } from "./pieces";
import { StagedCard } from "./StagedCard";
import { type PublishExtras, useSendContentPieceToWebsite } from "./publishApi";

interface Props {
  piece: ContentPieceDetail;
  busy: boolean;
  run: (action: () => Promise<unknown>, done: string) => Promise<void>;
}

/** The website step for a page, article or comparison page that goes to the website. It is marked posted by the website check, never by hand: here you see where it is and press Refresh status. Nothing is posted from here. */
export function PublishPanel({ piece, busy, run }: Props) {
  const refresh = useRefreshContentPiecePublishStatus();
  const send = useSendContentPieceToWebsite();
  const publish = piece.publish;
  if (!publish) return null;
  const extras = publish as typeof publish & PublishExtras;
  const blocked = extras.blocked ?? [];
  const unchecked = extras.gate === "unchecked";
  const extra = (
    <>
      {blocked.length > 0 ? (
        <p className="text-sm text-danger" role="status">
          Not ready to go live. Blocked: {blocked.join("; ")}
        </p>
      ) : null}
      {unchecked && blocked.length === 0 ? (
        <p className="text-sm text-fg-muted" role="status">
          Not yet checked{extras.gate_reason ? `: ${extras.gate_reason}` : ""}. You can still deploy it.
        </p>
      ) : null}
      {extras.can_send ? (
        <div>
          <Button disabled={busy || send.isPending} onClick={() => void run(() => send.mutateAsync({ pieceId: piece.id }), "Sent to the website staging area")}>
            Send again
          </Button>
        </div>
      ) : null}
    </>
  );
  if (publish.state === "staged" || publish.state === "edited" || publish.state === "live") return <StagedCard pieceId={piece.id} publish={publish} busy={busy} run={run}>{extra}</StagedCard>;
  const state = PUBLISH_STATE[publish.state];
  return (
    <section aria-label="Website" className="flex flex-col gap-2 rounded-lg border border-line p-3">
      <h3 className="flex flex-wrap items-center gap-2 text-sm font-medium">
        Website {state ? <Tag color={state.color}>{state.label}</Tag> : null}
      </h3>
      <p className="text-sm text-fg-muted">
        {state?.text ?? (publish.by_check_only ? "It goes to the website staging area once the website step is turned on. It is marked posted by the website check, not by hand. To post it by hand, clear its website section." : "No website section is set. Post it by hand, then say where.")}
      </p>
      {publish.missing.length > 0 && publish.state === "none" && publish.by_check_only ? <p className="text-sm text-fg-muted">Still to fill in: {publish.missing.join(", ")}.</p> : null}
      {publish.staging_url ? (
        <a className="break-all text-sm text-brand underline" href={publish.staging_url} target="_blank" rel="noreferrer">
          Open the staging copy
        </a>
      ) : null}
      {publish.live_url ? (
        <a className="break-all text-sm text-brand underline" href={publish.live_url} target="_blank" rel="noreferrer">
          Open the live page
        </a>
      ) : null}
      {blocked.length > 0 ? (
        <p className="text-sm text-danger" role="status">
          Not ready to go live. Blocked: {blocked.join("; ")}
        </p>
      ) : null}
      {unchecked && blocked.length === 0 ? (
        <p className="text-sm text-fg-muted" role="status">
          Not yet checked{extras.gate_reason ? `: ${extras.gate_reason}` : ""}. You can still deploy it.
        </p>
      ) : null}
      {publish.note ? <p className="text-sm text-fg-muted">{publish.note}</p> : null}
      {publish.checked_at ? <p className="text-xs text-fg-muted">Last checked {formatDateTime(utc(publish.checked_at))}</p> : null}
      {extras.can_send ? (
        <div>
          <Button disabled={busy || send.isPending} onClick={() => void run(() => send.mutateAsync({ pieceId: piece.id }), "Sent to the website staging area")}>
            {publish.state === "none" || publish.state === "failed" ? "Send to website" : "Send again"}
          </Button>
          <p className="mt-1 text-xs text-fg-muted">This puts it on the staging area only. A team member deploys it in Framer.</p>
        </div>
      ) : null}
      {publish.can_refresh ? (
        <div>
          <Button disabled={busy || refresh.isPending} onClick={() => void run(() => refresh.mutateAsync({ pieceId: piece.id }), "Checked the website")}>
            Refresh status
          </Button>
        </div>
      ) : null}
    </section>
  );
}
