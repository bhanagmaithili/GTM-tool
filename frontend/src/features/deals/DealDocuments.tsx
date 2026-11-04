import { useQueryClient } from "@tanstack/react-query";
import {
  Archive,
  ArchiveRestore,
  Download,
  ExternalLink,
  FileText,
  Link2,
  Mail,
  Search,
  Upload,
} from "lucide-react";
import { useRef, useState, type DragEvent } from "react";

import {
  getListDealDocumentsQueryKey,
  useListDealDocuments,
} from "@/shared/api/generated/deals/deals";
import type {
  DealDocument,
  DocumentSource,
} from "@/shared/api/generated/model";
import {
  archiveDealDocument,
  downloadDealDocument,
  linkDriveDocument,
  restoreDealDocument,
  uploadDealDocument,
} from "@/shared/api/legacyWork";
import { formatDate, formatRelative } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import {
  Button,
  Dialog,
  EmptyState,
  Field,
  Input,
  Skeleton,
  Switch,
  Tag,
  toast,
} from "@/shared/ui";
import { driveFileId } from "./driveLink";

const MAX_BYTES = 25 * 1024 * 1024;
// Files come from outside senders' email too, so only types the browser shows without running anything open in place (never HTML or SVG).
const INLINE =
  /^(application\/pdf|image\/(png|jpe?g|gif|webp)|text\/(plain|csv))$/;

function size(bytes: number | null): string {
  if (!bytes) return "";
  return bytes < 1024 * 1024
    ? `${Math.max(1, Math.round(bytes / 1024))} KB`
    : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** "PDF", "DOCX": from the name, else the content type. */
function fileType(
  doc: Pick<DealDocument, "filename" | "content_type" | "drive_link">,
): string {
  if (doc.drive_link) return "Drive";
  const extension = /\.([a-z0-9]{1,5})$/i.exec(doc.filename)?.[1];
  if (extension) return extension.toUpperCase();
  return (doc.content_type ?? "").split("/")[1]?.toUpperCase() ?? "";
}

/** Where it came from: the sender or uploader, and the email it came on. */
function sourceLine(source: DocumentSource): string {
  if (source.kind === "email")
    return `Email from ${source.by ?? "unknown sender"}`;
  return `${source.kind === "drive" ? "Linked" : "Uploaded"} by ${source.by ?? "someone"}`;
}

/** Every file from the deal's emails, sent and received, plus uploads and Drive links (spec 53.2). Remove archives; it can be restored. */
export function DealDocuments({
  dealId,
  canEdit,
  onOpenEmail,
}: {
  dealId: string;
  canEdit: boolean;
  onOpenEmail?: (emailId: string) => void;
}) {
  const now = useNow();
  const queryClient = useQueryClient();
  const [archived, setArchived] = useState(false);
  const [query, setQuery] = useState("");
  const [dragging, setDragging] = useState(false);
  const documents = useListDealDocuments(dealId, { archived });
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [linking, setLinking] = useState(false);
  const [drive, setDrive] = useState({ link: "", name: "" });
  const [preview, setPreview] = useState<{
    doc: DealDocument;
    url: string;
  } | null>(null);
  const refresh = () =>
    void queryClient.invalidateQueries({
      queryKey: getListDealDocumentsQueryKey(dealId),
    });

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
      if (file.size > MAX_BYTES) {
        toast.error(`${file.name} is over 25 MB; link it from Drive instead`);
        continue;
      }
      void run(() => uploadDealDocument(dealId, file), `${file.name} uploaded`);
    }
  };

  const drop = (event: DragEvent) => {
    event.preventDefault();
    setDragging(false);
    if (canEdit) upload(event.dataTransfer.files);
  };

  const open = async (doc: DealDocument) => {
    if (doc.drive_link)
      return window.open(doc.drive_link, "_blank", "noopener,noreferrer");
    try {
      const blob = await downloadDealDocument(dealId, doc.id);
      const url = URL.createObjectURL(blob);
      if (INLINE.test(doc.content_type ?? "")) setPreview({ doc, url });
      else save(url, doc.filename);
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : "The file didn't open",
      );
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

  const needle = query.trim().toLowerCase();
  const shown = (documents.data ?? []).filter(
    (doc) =>
      !needle ||
      doc.filename.toLowerCase().includes(needle) ||
      doc.sources.some((source) =>
        source.filename.toLowerCase().includes(needle),
      ),
  );
  const id = driveFileId(drive.link);
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        {canEdit ? (
          <>
            <input
              ref={input}
              type="file"
              multiple
              className="hidden"
              onChange={(event) => upload(event.target.files)}
              aria-label="Upload a document"
            />
            <Button
              size="sm"
              variant="primary"
              loading={busy && !linking}
              data-tour="deal-documents-upload"
              onClick={() => input.current?.click()}
            >
              <Upload /> Upload
            </Button>
            <Button size="sm" onClick={() => setLinking(true)}>
              <Link2 /> Link from Drive
            </Button>
          </>
        ) : null}
        <span className="relative min-w-40 flex-1">
          <Search
            aria-hidden
            className="pointer-events-none absolute top-1/2 left-2 size-3.5 -translate-y-1/2 text-fg-subtle"
          />
          <Input
            aria-label="Search documents"
            placeholder="Search by name"
            className="pl-7"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
        </span>
        <Switch
          checked={archived}
          onChange={setArchived}
          label="Show archived"
        />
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
              <li
                key={doc.id}
                className="flex flex-wrap items-start gap-x-3 gap-y-1 px-3 py-2"
                data-tour={index === 0 ? "deal-documents-row-0" : undefined}
              >
                {doc.from_email ? (
                  <Mail
                    aria-hidden
                    className="mt-0.5 size-4 shrink-0 text-fg-muted"
                  />
                ) : (
                  <FileText
                    aria-hidden
                    className="mt-0.5 size-4 shrink-0 text-fg-muted"
                  />
                )}
                <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                  <span className="flex min-w-0 items-center gap-2">
                    <button
                      type="button"
                      onClick={() => void open(doc)}
                      className="min-w-0 truncate text-left text-sm font-medium text-fg hover:underline"
                    >
                      {doc.filename}
                    </button>
                    {fileType(doc) ? (
                      <Tag color={doc.drive_link ? "blue" : "gray"}>
                        {fileType(doc)}
                      </Tag>
                    ) : null}
                    {doc.drive_link ? (
                      <ExternalLink
                        aria-hidden
                        className="size-3.5 shrink-0 text-fg-subtle"
                      />
                    ) : null}
                  </span>
                  {(doc.sources.length ? doc.sources : [null]).map(
                    (source, at) =>
                      source ? (
                        <span key={at} className="text-xs text-fg-subtle">
                          {sourceLine(source)} · {formatDate(source.at)}
                          {source.kind === "email" &&
                          source.email_id &&
                          onOpenEmail ? (
                            <>
                              {" · "}
                              <button
                                type="button"
                                className="text-accent hover:underline"
                                onClick={() =>
                                  onOpenEmail(source.email_id as string)
                                }
                              >
                                {source.email_subject
                                  ? `“${source.email_subject}”`
                                  : "Open the email"}
                              </button>
                            </>
                          ) : null}
                        </span>
                      ) : (
                        <span key={at} className="text-xs text-fg-subtle">
                          {[doc.uploaded_by, formatRelative(doc.at, now)]
                            .filter(Boolean)
                            .join(" · ")}
                        </span>
                      ),
                  )}
                  {doc.opens_from_gmail ? (
                    <span className="text-xs text-fg-subtle">
                      Older than 180 days: opens from Gmail
                    </span>
                  ) : null}
                  {doc.archived_at ? (
                    <span className="text-xs text-fg-subtle">
                      Archived{doc.archived_by ? ` by ${doc.archived_by}` : ""}{" "}
                      · {formatDate(doc.archived_at)}
                    </span>
                  ) : null}
                </span>
                <span className="text-xs whitespace-nowrap text-fg-subtle">
                  {size(doc.size_bytes)}
                </span>
                {canEdit ? (
                  doc.archived_at ? (
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={busy}
                      onClick={() =>
                        void run(
                          () => restoreDealDocument(dealId, doc.id),
                          `${doc.filename} restored`,
                        )
                      }
                    >
                      <ArchiveRestore /> Restore
                    </Button>
                  ) : (
                    <Button
                      size="icon"
                      variant="ghost"
                      aria-label={`Archive ${doc.filename}`}
                      disabled={busy}
                      onClick={() =>
                        void run(
                          () => archiveDealDocument(dealId, doc.id),
                          `${doc.filename} archived; Show archived brings it back`,
                        )
                      }
                    >
                      <Archive />
                    </Button>
                  )
                ) : null}
              </li>
            ))}
          </ul>
        ) : needle ? (
          <EmptyState
            title="No document matches"
            description="Search looks at file names."
          />
        ) : archived ? (
          <EmptyState
            title="Nothing archived"
            description="Archived files show here and can be restored."
          />
        ) : (
          <EmptyState
            title="No documents yet"
            description="Files sent or received in the deal's email show here on their own. Upload the proposal, MSA or deck, drop it here, or link it from Drive."
          />
        )}
      </div>
      <Dialog
        open={linking}
        onOpenChange={setLinking}
        title="Link a Drive file"
        description="Paste the file's share link. Nothing is copied; Drive's own sharing decides who can open it."
        footer={
          <Button
            variant="primary"
            disabled={!id}
            loading={busy}
            onClick={() =>
              id &&
              void run(
                () =>
                  linkDriveDocument(
                    dealId,
                    id,
                    drive.name.trim() || "Drive file",
                    drive.link.trim(),
                  ),
                "Linked from Drive",
              ).then(
                (ok) =>
                  ok && (setLinking(false), setDrive({ link: "", name: "" })),
              )
            }
          >
            Link it
          </Button>
        }
      >
        <div className="flex flex-col gap-3">
          <Field
            label="Share link"
            error={
              drive.link && !id
                ? "That doesn't look like a Drive file link"
                : undefined
            }
          >
            <Input
              value={drive.link}
              onChange={(event) =>
                setDrive({ ...drive, link: event.target.value })
              }
              placeholder="https://drive.google.com/file/d/…"
            />
          </Field>
          <Field label="Name">
            <Input
              value={drive.name}
              onChange={(event) =>
                setDrive({ ...drive, name: event.target.value })
              }
              placeholder="Acme MSA v3"
            />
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
            <img
              src={preview.url}
              alt={preview.doc.filename}
              className="max-h-[70vh] w-full object-contain"
            />
          ) : (
            <iframe
              src={preview.url}
              title={preview.doc.filename}
              className="h-[70vh] w-full rounded-md border border-line"
            />
          )}
        </Dialog>
      ) : null}
    </div>
  );
}
