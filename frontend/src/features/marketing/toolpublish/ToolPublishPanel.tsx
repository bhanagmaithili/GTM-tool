import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import {
  getGetContentPieceToolPublishQueryKey, useActOnContentPieceToolPublish, useChangeContentPieceToolDetails, useGetContentPieceToolPublish, useRefreshContentPieceToolStatus,
} from "@/shared/api/generated/content/content";
import type { ContentPieceDetail, ToolPublishAction } from "@/shared/api/generated/model";
import { formatDateTime } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Button, Dialog, Field, Input, Skeleton, Tag, toast } from "@/shared/ui";
import { FramerNotes } from "./FramerNotes";
import { DETAIL_LABEL, effectLabel, FRAMER_STATUS, HIDDEN_DETAILS, isFramer, sameWords, STATE_COLOR } from "./labels";

const say = (error: unknown) => toast.error(error instanceof Error ? error.message : "That didn't go through. Nothing was sent.");

/**
 * Where an approved LinkedIn post, newsletter or pitch stands in its tool (X-2), and the buttons the server allows now. Each button does one thing to one piece:
 * there is no send-all. Nothing is posted until its owner clicks, and while the slot is off the piece is posted by hand as before. The server decides who may press what.
 */
export function ToolPublishPanel({ piece }: { piece: Pick<ContentPieceDetail, "id" | "status"> }) {
  const view = useGetContentPieceToolPublish(piece.id);
  const { data: me } = useMe();
  const client = useQueryClient();
  const act = useActOnContentPieceToolPublish();
  const refresh = useRefreshContentPieceToolStatus();
  const save = useChangeContentPieceToolDetails();
  const [form, setForm] = useState<Record<string, string>>({});
  const [confirming, setConfirming] = useState<ToolPublishAction | null>(null);
  const data = view.data;
  if (view.isLoading) return <Skeleton className="h-16 w-full" />;
  if (data && !data.slot && data.note) return <p role="status" className="rounded-md border border-line px-3 py-2 text-sm text-fg-muted">{data.note}</p>; // a Framer kind whose channel is blank or wrong: said, never skipped silently
  if (!data || !data.slot) return null; // no tool is built for this kind of piece
  const admin = Boolean(me?.is_admin);
  if (!data.on) {
    return admin ? (
      <p className="text-sm text-fg-muted">
        The {data.tool ?? "tool"} slot is off, or its connection is not saved yet, so this is posted by hand. <Link className="text-brand underline" to="/marketing/publish-slots">Publish slots</Link>
      </p>
    ) : null;
  }
  const shown = data.details as Record<string, unknown>;
  const busy = act.isPending || refresh.isPending || save.isPending;
  const reload = () => {
    void client.invalidateQueries({ queryKey: getGetContentPieceToolPublishQueryKey(piece.id) });
    void client.invalidateQueries({ predicate: (query) => String(query.queryKey[0] ?? "").startsWith("/api/v2/content-pieces") });
  };
  const press = async (action: ToolPublishAction) => {
    setConfirming(null);
    try {
      await act.mutateAsync({ pieceId: piece.id, action: action.name });
      toast.success(`${effectLabel(data.slot, action.name, action.label)}: done`);
    } catch (error) {
      say(error);
    }
    reload();
  };
  const check = async () => {
    try {
      await refresh.mutateAsync({ pieceId: piece.id });
    } catch (error) {
      say(error);
    }
    reload();
  };
  const keep = async () => {
    try {
      await save.mutateAsync({ pieceId: piece.id, data: { details: form } });
      toast.success("Saved");
      setForm({});
    } catch (error) {
      say(error);
    }
    reload();
  };
  return (
    <section aria-label={data.tool ?? "Tool"} className="flex flex-col gap-2 rounded-lg border border-line p-3">
      <h3 className="flex flex-wrap items-center gap-2 text-sm font-medium">
        {data.tool} <Tag color={STATE_COLOR[data.state] ?? "gray"}>{data.words ?? data.state}</Tag>
      </h3>
      {data.state === "ready" ? <p className="text-sm text-fg-muted">Approved. Nothing is posted until its owner clicks the button below.</p> : null}
      {isFramer(data.slot) ? <FramerNotes state={data.state} details={shown} /> : null}
      {data.open_url && data.state === "staged" ? (
        <p className="text-sm text-fg-muted">
          Upload the video on our YouTube channel, then paste its link below. The CRM uploads nothing and marks it public when YouTube says it is.{" "}
          <a className="text-brand underline" href={data.open_url} target="_blank" rel="noreferrer">
            Open our YouTube channel
          </a>
        </p>
      ) : null}
      {!isFramer(data.slot) && !data.open_url && data.state === "staged" ? <p className="text-sm text-fg-muted">A draft is waiting in {data.tool}. A person sends it from there; the CRM does not send it.</p> : null}
      {data.state === "live" && data.live_at ? <p className="text-sm text-fg-muted">Done {formatDateTime(data.live_at)}.</p> : null}
      {data.slot === "marketing.email_publish" && typeof (data.details as Record<string, unknown>).campaign_id === "number" ? (
        <p className="text-sm text-fg-muted">
          Campaign #{String((data.details as Record<string, unknown>).campaign_id)}
          {" "}
          <a className="text-brand underline" href={typeof (data.details as Record<string, unknown>).campaign_url === "string" ? String((data.details as Record<string, unknown>).campaign_url) : `https://app.brevo.com/marketing-campaign/edit/${String((data.details as Record<string, unknown>).campaign_id)}`} target="_blank" rel="noreferrer">
            Open in Brevo
          </a>
        </p>
      ) : null}
      {data.url ? (
        <a className="break-all text-sm text-brand underline" href={data.url} target="_blank" rel="noreferrer">
          {isFramer(data.slot) ? "Open the live page" : `Open it in ${data.tool}`}
        </a>
      ) : null}
      {data.state === "failed" && data.note ? (
        <p role="alert" className="rounded-md border border-danger px-3 py-2 text-sm text-danger">
          {data.note}
        </p>
      ) : data.note && !(isFramer(data.slot) && [FRAMER_STATUS[String(shown.framer ?? "")] ?? "", String(shown.staging_words ?? "")].some((said) => sameWords(said, data.note ?? ""))) ? (
        <p className="text-sm text-fg-muted">{data.note}</p>
      ) : null}
      {Object.entries(shown).filter(([name, value]) => !HIDDEN_DETAILS.has(name) && (!isFramer(data.slot) || name in DETAIL_LABEL || data.detail_names.includes(name)) && typeof value === "string" && value).map(([name, value]) => (
        <p key={name} className="text-sm text-fg-muted">
          {DETAIL_LABEL[name] ?? name}: {String(value)}
        </p>
      ))}
      {data.can_edit_details && data.detail_names.length > 0 ? (
        <div className="flex flex-col gap-2">
          {data.detail_names.map((name) => (
            <Field key={name} label={DETAIL_LABEL[name] ?? name}>
              <Input value={form[name] ?? String(shown[name] ?? "")} onChange={(event) => setForm({ ...form, [name]: event.target.value })} />
            </Field>
          ))}
          <div>
            <Button disabled={busy || Object.keys(form).length === 0} onClick={() => void keep()}>
              Save these
            </Button>
          </div>
        </div>
      ) : null}
      <div className="flex flex-wrap gap-2">
        {data.actions.map((action) => (
          <Button key={action.name} variant={action.name === "post" ? "primary" : "secondary"} disabled={busy} onClick={() => (action.confirm ? setConfirming(action) : void press(action))}>
            {effectLabel(data.slot, action.name, action.label)}
          </Button>
        ))}
        {data.can_refresh ? (
          <Button disabled={busy} onClick={() => void check()}>
            Refresh status
          </Button>
        ) : null}
      </div>
      {admin ? (
        <Link className="text-xs text-brand underline" to="/marketing/publish-slots">
          Publish slots (admins)
        </Link>
      ) : null}
      {confirming ? (
        <Dialog
          open
          onOpenChange={(open) => !open && setConfirming(null)}
          title={effectLabel(data.slot, confirming.name, confirming.label)}
          description={confirming.confirm}
          footer={
            <>
              <Button onClick={() => setConfirming(null)}>Cancel</Button>
              <Button variant="primary" onClick={() => void press(confirming)}>
                {effectLabel(data.slot, confirming.name, confirming.label)}
              </Button>
            </>
          }
        >
          <p className="text-sm text-fg-muted">It affects this one piece only.</p>
        </Dialog>
      ) : null}
    </section>
  );
}
