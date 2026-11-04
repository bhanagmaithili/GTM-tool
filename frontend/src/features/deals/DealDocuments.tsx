import { useQueryClient } from "@tanstack/react-query";
import { Link2, Search, Upload } from "lucide-react";
import { useRef, useState, type DragEvent } from "react";

import { getListDealDocumentsQueryKey, useListDealDocuments } from "@/shared/api/generated/deals/deals";
import type { DealDocument } from "@/shared/api/generated/model";
import { archiveDealDocument, downloadDealDocument, linkDriveDocument, restoreDealDocument, uploadDealDocument } from "@/shared/api/legacyWork";
import { useNow } from "@/shared/lib/useNow";
import { Button, EmptyState, Input, Skeleton, Switch, toast } from "@/shared/ui";
import { DriveLinkDialog, PreviewDialog } from "./DocumentDialogs";
import { DocumentRow } from "./DocumentRow";

const MAX_BYTES = 25 * 1024 * 1024;
// Files come from outside senders' email too, so only types the browser shows without running anything open in place (never HTML or SVG).
const INLINE = /^(application\/pdf|image\/(png|jpe?g|gif|webp)|text\/(plain|csv))$/;

function save(url: string, filename: string) {
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
}

/** Every file from the deal's emails, sent and received, plus uploads and Drive links (spec 53.2). Remove archives; it can be restored. */
export function DealDocuments({ dealId, canEdit, onOpenEmail }: { dealId: string; canEdit: boolean; onOpenEmail?: (emailId: string) => void }) {
  const now = useNow();
  const queryClient = useQueryClient();
  const [archived, setArchived] = useState(false);
  const [query, setQuery] = useState("");
  const [dragging, setDragging] = useState(false);
  const documents = useListDealDocuments(dealId, { archived });
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [linking, setLinking] = useState(false);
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

  const upload = (files: FileList | File[] | null | undefined) => {
    for (const file of Array.from(files ?? [])) {
      if (file.size > MAX_BYTES) toast.error(`${file.name} is over 25 MB; link it from Drive instead`);
      else void run(() => uploadDealDocument(dealId, file), `${file.name} uploaded`);
    }
  };

  const drop = (event: DragEvent) => {
    event.preventDefault();
    setDragging(false);
    if (canEdit && !archived) upload(event.dataTransfer.files);
  };

  const open = async (doc: DealDocument) => {
    if (doc.drive_link) return window.open(doc.drive_link, "_blank", "noopener,noreferrer");
    try {
      const url = URL.createObjectURL(await downloadDealDocument(dealId, doc.id));
      if (INLINE.test(doc.content_type ?? "")) setPreview({ doc, url });
      else save(url, doc.filename);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The file didn't open");
    }
  };

  const closePreview = () => {
    if (preview) URL.revokeObjectURL(preview.url);
    setPreview(null);
  };

  const needle = query.trim().toLowerCase();
  const shown = (documents.data ?? []).filter((doc) => !needle || [doc.filename, ...doc.sources.map((source) => source.filename)].some((name) => name.toLowerCase().includes(needle)));
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        {canEdit ? (
          <>
            <input ref={input} type="file" multiple className="hidden" onChange={(event) => upload(event.target.files)} aria-label="Upload a document" />
            <Button size="sm" variant="primary" loading={busy && !linking} data-tour="deal-documents-upload" onClick={() => input.current?.click()}>
              <Upload /> Upload
            </Button>
            <Button size="sm" onClick={() => setLinking(true)}>
              <Link2 /> Link from Drive
            </Button>
          </>
        ) : null}
        <span className="relative min-w-40 flex-1">
          <Search aria-hidden className="pointer-events-none absolute top-1/2 left-2 size-3.5 -translate-y-1/2 text-fg-subtle" />
          <Input aria-label="Search documents" placeholder="Search by name" className="pl-7" value={query} onChange={(event) => setQuery(event.target.value)} />
        </span>
        <Switch checked={archived} onChange={setArchived} label="Show archived" />
        <span className="text-xs text-fg-muted">Show archived</span>
      </div>
      <div
        data-tour="deal-documents-list"
        onDragOver={(event) => {
          if (!canEdit || archived) return;
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={drop}
        className={`rounded-lg ${dragging ? "ring-2 ring-accent" : ""}`}
      >
        {documents.isLoading ? (
          <Skeleton className="h-24" />
        ) : shown.length ? (
          <ul className="divide-y divide-line-subtle rounded-lg border border-line">
            {shown.map((doc, index) => (
              <DocumentRow
                key={doc.id}
                doc={doc}
                index={index}
                now={now}
                canEdit={canEdit}
                busy={busy}
                onOpen={() => void open(doc)}
                onArchive={() => void run(() => archiveDealDocument(dealId, doc.id), `${doc.filename} archived; Show archived brings it back`)}
                onRestore={() => void run(() => restoreDealDocument(dealId, doc.id), `${doc.filename} restored`)}
                onOpenEmail={onOpenEmail}
              />
            ))}
          </ul>
        ) : needle ? (
          <EmptyState title="No document matches" description="Search looks at file names." />
        ) : archived ? (
          <EmptyState title="Nothing archived" description="Archived files show here and can be restored." />
        ) : (
          <EmptyState title="No documents yet" description="Files sent or received in the deal's email show here on their own. Upload the proposal, MSA or deck, drop it here, or link it from Drive." />
        )}
      </div>
      <DriveLinkDialog
        open={linking}
        busy={busy}
        onOpenChange={setLinking}
        onLink={async (id, name, link) => {
          const ok = await run(() => linkDriveDocument(dealId, id, name, link), "Linked from Drive");
          if (ok) setLinking(false);
          return ok;
        }}
      />
      {preview ? <PreviewDialog doc={preview.doc} url={preview.url} onClose={closePreview} onSave={() => save(preview.url, preview.doc.filename)} /> : null}
    </div>
  );
}
