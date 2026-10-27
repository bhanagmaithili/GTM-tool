import { useQueryClient } from "@tanstack/react-query";
import { Download, ExternalLink, FileText, Link2, Trash2, Upload } from "lucide-react";
import { useRef, useState } from "react";

import { getListDealDocumentsQueryKey, useListDealDocuments } from "@/shared/api/generated/deals/deals";
import type { DealDocument } from "@/shared/api/generated/model";
import { deleteDealDocument, downloadDealDocument, linkDriveDocument, uploadDealDocument } from "@/shared/api/legacyWork";
import { formatRelative } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { Button, Dialog, EmptyState, Field, Input, Skeleton, Tag, toast } from "@/shared/ui";
import { driveFileId } from "./driveLink";

const MAX_BYTES = 20 * 1024 * 1024;
const INLINE = /^(application\/pdf|image\/|text\/|application\/json)/;

function size(bytes: number | null): string {
  if (!bytes) return "";
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** Proposals, MSAs and decks for the deal: uploaded here or linked from Drive. */
export function DealDocuments({ dealId, canEdit }: { dealId: string; canEdit: boolean }) {
  const now = useNow();
  const queryClient = useQueryClient();
  const documents = useListDealDocuments(dealId);
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [linking, setLinking] = useState(false);
  const [drive, setDrive] = useState({ link: "", name: "" });
  const [preview, setPreview] = useState<{ doc: DealDocument; url: string } | null>(null);
  const refresh = () => void queryClient.invalidateQueries({ queryKey: getListDealDocumentsQueryKey(dealId) });

  const run = async (action: () => Promise<unknown>, done: string) => {
    setBusy(true);
    try {
      await action();
      toast.success(done);
      refresh();
      return true;
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't work");
      return false;
    } finally {
      setBusy(false);
    }
  };

  const upload = (file: File | undefined) => {
    if (!file) return;
    if (file.size > MAX_BYTES) return toast.error("Files up to 20 MB only; link bigger ones from Drive");
    void run(() => uploadDealDocument(dealId, file), `${file.name} uploaded`);
  };

  const open = async (doc: DealDocument) => {
    if (doc.drive_link) return window.open(doc.drive_link, "_blank", "noopener,noreferrer");
    try {
      const blob = await downloadDealDocument(dealId, doc.id);
      const url = URL.createObjectURL(blob);
      if (INLINE.test(doc.content_type ?? blob.type)) setPreview({ doc, url });
      else save(url, doc.filename);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The file didn't open");
    }
  };

  const save = (url: string, filename: string) => {
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.click();
  };

  const closePreview = () => {
    if (preview) URL.revokeObjectURL(preview.url);
    setPreview(null);
  };

  const id = driveFileId(drive.link);
  return (
    <div className="flex flex-col gap-3">
      {canEdit ? (
        <div className="flex flex-wrap gap-2">
          <input ref={input} type="file" className="hidden" onChange={(event) => upload(event.target.files?.[0])} aria-label="Upload a document" />
          <Button size="sm" variant="primary" loading={busy && !linking} onClick={() => input.current?.click()}>
            <Upload /> Upload
          </Button>
          <Button size="sm" onClick={() => setLinking(true)}>
            <Link2 /> Link from Drive
          </Button>
        </div>
      ) : null}
      {documents.isLoading ? (
        <Skeleton className="h-24" />
      ) : documents.data?.length ? (
        <ul className="divide-y divide-line-subtle rounded-lg border border-line">
          {documents.data.map((doc) => (
            <li key={doc.id} className="flex items-center gap-3 px-3 py-2">
              <FileText aria-hidden className="size-4 shrink-0 text-fg-muted" />
              <button type="button" onClick={() => void open(doc)} className="min-w-0 flex-1 truncate text-left text-sm font-medium text-fg hover:underline">
                {doc.filename}
              </button>
              {doc.drive_link ? <Tag color="blue">Drive</Tag> : null}
              <span className="text-xs whitespace-nowrap text-fg-subtle">
                {[size(doc.size_bytes), doc.uploaded_by, formatRelative(doc.at, now)].filter(Boolean).join(" · ")}
              </span>
              {doc.drive_link ? <ExternalLink aria-hidden className="size-3.5 text-fg-subtle" /> : null}
              {canEdit ? (
                <Button size="icon" variant="ghost" aria-label={`Delete ${doc.filename}`} onClick={() => window.confirm(`Delete ${doc.filename}?`) && void run(() => deleteDealDocument(dealId, doc.id), "Document deleted")}>
                  <Trash2 />
                </Button>
              ) : null}
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState title="No documents yet" description="Upload the proposal, MSA or deck, or link it from Drive so the whole team finds it here." />
      )}
      <Dialog
        open={linking}
        onOpenChange={setLinking}
        title="Link a Drive file"
        description="Paste the file's share link. Nothing is copied; Drive's own sharing decides who can open it."
        footer={
          <Button variant="primary" disabled={!id} loading={busy} onClick={() => id && void run(() => linkDriveDocument(dealId, id, drive.name.trim() || "Drive file", drive.link.trim()), "Linked from Drive").then((ok) => ok && (setLinking(false), setDrive({ link: "", name: "" })))}>
            Link it
          </Button>
        }
      >
        <div className="flex flex-col gap-3">
          <Field label="Share link" error={drive.link && !id ? "That doesn't look like a Drive file link" : undefined}>
            <Input value={drive.link} onChange={(event) => setDrive({ ...drive, link: event.target.value })} placeholder="https://drive.google.com/file/d/…" />
          </Field>
          <Field label="Name">
            <Input value={drive.name} onChange={(event) => setDrive({ ...drive, name: event.target.value })} placeholder="Acme MSA v3" />
          </Field>
        </div>
      </Dialog>
      {preview ? (
        <Dialog
          open
          onOpenChange={(next) => !next && closePreview()}
          title={preview.doc.filename}
          className="w-[min(60rem,calc(100vw-2rem))]"
          footer={
            <Button onClick={() => save(preview.url, preview.doc.filename)}>
              <Download /> Download
            </Button>
          }
        >
          {(preview.doc.content_type ?? "").startsWith("image/") ? (
            <img src={preview.url} alt={preview.doc.filename} className="max-h-[70vh] w-full object-contain" />
          ) : (
            <iframe src={preview.url} title={preview.doc.filename} className="h-[70vh] w-full rounded-md border border-line" />
          )}
        </Dialog>
      ) : null}
    </div>
  );
}
