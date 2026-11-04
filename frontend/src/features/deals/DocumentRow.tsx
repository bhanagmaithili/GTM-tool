import { Archive, ArchiveRestore, ExternalLink, FileText, Mail } from "lucide-react";

import type { DealDocument, DocumentSource } from "@/shared/api/generated/model";
import { formatDate, formatRelative } from "@/shared/lib/format";
import { Button, Tag } from "@/shared/ui";

function size(bytes: number | null): string {
  if (!bytes) return "";
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** "PDF", "DOCX": from the name, else the content type. */
function fileType(doc: DealDocument): string {
  if (doc.drive_link) return "Drive";
  const extension = /\.([a-z0-9]{1,5})$/i.exec(doc.filename)?.[1];
  if (extension) return extension.toUpperCase();
  return (doc.content_type ?? "").split("/")[1]?.toUpperCase() ?? "";
}

/** Where it came from: the sender or uploader. */
function sourceLine(source: DocumentSource): string {
  if (source.kind === "email") return `Email from ${source.by ?? "unknown sender"}`;
  return `${source.kind === "drive" ? "Linked" : "Uploaded"} by ${source.by ?? "someone"}`;
}

interface Props {
  doc: DealDocument;
  index: number;
  now: Date;
  canEdit: boolean;
  busy: boolean;
  onOpen: () => void;
  onArchive: () => void;
  onRestore: () => void;
  onOpenEmail?: (emailId: string) => void;
}

/** One file: its name and type, every email and upload it came from (with a link to the email), and archive or restore. */
export function DocumentRow({ doc, index, now, canEdit, busy, onOpen, onArchive, onRestore, onOpenEmail }: Props) {
  const Icon = doc.from_email ? Mail : FileText;
  const type = fileType(doc);
  return (
    <li className="flex flex-wrap items-start gap-x-3 gap-y-1 px-3 py-2" data-tour={`deal-documents-row-${index}`}>
      <Icon aria-hidden className="mt-0.5 size-4 shrink-0 text-fg-muted" />
      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="flex min-w-0 items-center gap-2">
          <button type="button" onClick={onOpen} className="min-w-0 truncate text-left text-sm font-medium text-fg hover:underline">
            {doc.filename}
          </button>
          {type ? <Tag color={doc.drive_link ? "blue" : "gray"}>{type}</Tag> : null}
          {doc.drive_link ? <ExternalLink aria-hidden className="size-3.5 shrink-0 text-fg-subtle" /> : null}
        </span>
        {doc.sources.length ? (
          doc.sources.map((source, at) => (
            <span key={at} className="text-xs text-fg-subtle">
              {sourceLine(source)} · {formatDate(source.at)}
              {source.kind === "email" && source.email_id && onOpenEmail ? (
                <>
                  {" · "}
                  <button type="button" className="text-accent hover:underline" onClick={() => onOpenEmail(source.email_id as string)}>
                    {source.email_subject ? `“${source.email_subject}”` : "Open the email"}
                  </button>
                </>
              ) : null}
            </span>
          ))
        ) : (
          <span className="text-xs text-fg-subtle">{[doc.uploaded_by, formatRelative(doc.at, now)].filter(Boolean).join(" · ")}</span>
        )}
        {doc.opens_from_gmail ? <span className="text-xs text-fg-subtle">Older than 180 days: opens from Gmail</span> : null}
        {doc.archived_at ? (
          <span className="text-xs text-fg-subtle">
            Archived{doc.archived_by ? ` by ${doc.archived_by}` : ""} · {formatDate(doc.archived_at)}
          </span>
        ) : null}
      </span>
      <span className="text-xs whitespace-nowrap text-fg-subtle">{size(doc.size_bytes)}</span>
      {canEdit && doc.archived_at ? (
        <Button size="sm" variant="ghost" disabled={busy} onClick={onRestore}>
          <ArchiveRestore /> Restore
        </Button>
      ) : canEdit ? (
        <Button size="icon" variant="ghost" aria-label={`Archive ${doc.filename}`} disabled={busy} onClick={onArchive}>
          <Archive />
        </Button>
      ) : null}
    </li>
  );
}
