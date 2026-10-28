import { ExternalLink, RefreshCw, Trash2 } from "lucide-react";
import { useState } from "react";

import { deleteKnowledgeSource, updateKnowledgeSource, useGetKnowledgeSource } from "@/shared/api/generated/knowledge/knowledge";
import type { KnowledgeSourceDetail, PicklistOption } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { fetchKnowledgeSource } from "@/shared/api/legacyIntegrations";
import { formatDateTime, formatNumber } from "@/shared/lib/format";
import { Button, Dialog, Field, Input, Select, Skeleton, Tag, Textarea, toast } from "@/shared/ui";
import { BriefEditor } from "./BriefEditor";
import { AudiencePicker, ModePicker } from "./SourceFields";
import type { Audience } from "./knowledge";

interface Props {
  sourceId: string;
  kinds: PicklistOption[];
  canEdit: boolean;
  directLimit: number;
  onClose: () => void;
  onChanged: () => Promise<unknown>;
}

const FROM = { google: "Google", pdf: "PDF", text: "Pasted text" } as const;

function Details({ source, kinds, canEdit, onSaved }: { source: KnowledgeSourceDetail; kinds: PicklistOption[]; canEdit: boolean; onSaved: () => Promise<unknown> }) {
  const [title, setTitle] = useState(source.title);
  const [kind, setKind] = useState(source.kind);
  const [audience, setAudience] = useState<Audience[]>(source.audience);
  const [mode, setMode] = useState(source.mode);
  const [text, setText] = useState(source.text ?? "");
  const [busy, setBusy] = useState(false);
  const textChanged = source.text !== null && source.text !== undefined && text !== source.text;
  const dirty = title !== source.title || kind !== source.kind || mode !== source.mode || audience.join() !== source.audience.join() || textChanged;

  const save = async () => {
    setBusy(true);
    try {
      await updateKnowledgeSource(source.id, { title, kind, audience, mode, text: textChanged ? text : undefined });
      toast.success("Saved");
      await onSaved();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That wasn't saved");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="flex flex-col gap-3">
      <Field label="Title">
        <Input value={title} onChange={(event) => setTitle(event.target.value)} readOnly={!canEdit} />
      </Field>
      <Field label="Kind">
        <Select value={kind} onChange={(event) => setKind(event.target.value)} disabled={!canEdit}>
          {kinds.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </Select>
      </Field>
      <AudiencePicker value={audience} onChange={setAudience} disabled={!canEdit} />
      <ModePicker value={mode} onChange={setMode} disabled={!canEdit} />
      {source.origin === "text" && canEdit ? (
        <Field label="Text" hint="Edit the pasted text; Zippy searches the new version at once.">
          <Textarea value={text} onChange={(event) => setText(event.target.value)} rows={6} />
        </Field>
      ) : null}
      {canEdit ? (
        <div>
          <Button size="sm" variant="primary" disabled={!dirty || !title.trim()} loading={busy} onClick={() => void save()}>
            Save changes
          </Button>
        </div>
      ) : null}
    </section>
  );
}

/** One source: its settings, what Zippy keeps in mind from it, the stored text, and Refresh and Remove. */
export function SourceSheet({ sourceId, kinds, canEdit, directLimit, onClose, onChanged }: Props) {
  const detail = useGetKnowledgeSource(sourceId);
  const [working, setWorking] = useState<"refresh" | "remove" | null>(null);
  const source = detail.data;
  const changed = async () => {
    await Promise.all([detail.refetch(), onChanged()]);
  };

  const refresh = async () => {
    setWorking("refresh");
    try {
      const { status } = await fetchKnowledgeSource(sourceId);
      await changed();
      if (status === "error") toast.error("The CRM couldn't read the file", { description: detail.data?.error ?? undefined });
      else toast.success(status === "unchanged" ? "Already up to date" : "Fetched the latest version");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't go through");
    } finally {
      setWorking(null);
    }
  };
  const remove = async () => {
    if (!source || !window.confirm(`Remove ${source.title}? Zippy stops using it straight away.`)) return;
    setWorking("remove");
    try {
      await deleteKnowledgeSource(sourceId);
      toast.success(`${source.title} removed`);
      await onChanged();
      onClose();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That wasn't removed");
      setWorking(null);
    }
  };

  return (
    <Dialog open side="right" onOpenChange={(open) => !open && onClose()} title={source?.title ?? "Source"} description={source ? `${FROM[source.origin]} · ${formatNumber(source.words)} words` : undefined}>
      {!source ? (
        <Skeleton className="h-64" />
      ) : (
        <div className="flex flex-col gap-6 overflow-y-auto">
          <div className="flex flex-wrap items-center gap-2 text-xs text-fg-muted">
            {source.status === "pending" ? <Tag color="blue">Waiting to be fetched</Tag> : source.status === "error" ? <Tag color="red">Can't be read</Tag> : <Tag color="green">Ready</Tag>}
            {source.synced_at ? <span>Checked {formatDateTime(source.synced_at)}</span> : null}
            {source.remote_modified_at ? <span>· Changed in Google {formatDateTime(source.remote_modified_at)}</span> : null}
          </div>
          {source.error ? <p className="text-sm text-danger">{source.error}</p> : null}
          <div className="flex flex-wrap gap-2">
            {source.url ? (
              <Button size="sm" variant="secondary" asChild>
                <a href={source.url} target="_blank" rel="noreferrer">
                  <ExternalLink /> Open in Google
                </a>
              </Button>
            ) : null}
            {source.origin === "google" && canEdit ? (
              <Button size="sm" variant="secondary" loading={working === "refresh"} disabled={working !== null} onClick={() => void refresh()}>
                <RefreshCw /> Refresh from Google
              </Button>
            ) : null}
            {canEdit ? (
              <Button size="sm" variant="ghost" loading={working === "remove"} disabled={working !== null} onClick={() => void remove()}>
                <Trash2 /> Remove
              </Button>
            ) : null}
          </div>
          <Details key={`details-${source.updated_at}`} source={source} kinds={kinds} canEdit={canEdit} onSaved={changed} />
          <BriefEditor key={`brief-${source.updated_at}-${source.synced_at}`} source={source} canEdit={canEdit} directLimit={directLimit} onSaved={changed} />
          <section className="flex flex-col gap-2">
            <h3 className="text-sm font-medium text-fg">What the CRM read</h3>
            <p className="max-h-80 overflow-y-auto rounded-md border border-line-subtle bg-surface-raised p-3 text-xs whitespace-pre-wrap text-fg-muted">
              {source.preview || "Nothing yet."}
              {source.preview.length >= 4000 ? "\n…" : ""}
            </p>
          </section>
        </div>
      )}
    </Dialog>
  );
}
