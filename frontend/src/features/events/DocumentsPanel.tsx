import { useState } from "react";

import { archiveEventDocument, linkEventDocument } from "@/shared/api/generated/events/events";
import type { DocumentView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Card, CardBody, CardHeader, Field, Input, Select, toast } from "@/shared/ui";
import { DOC_KIND_LABELS } from "./labels";
import { StatusOptions } from "./logistics/Section";
import { humanise } from "./logistics/shared";

/** True for a web link that starts with https:// and has a host. */
function isHttpsLink(text: string): boolean {
  try {
    const link = new URL(text.trim());
    return link.protocol === "https:" && link.hostname.includes(".");
  } catch {
    return false;
  }
}

const addedOn = (iso: string) => {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
};

/** The documents grouped by kind: the known kinds in their usual order, then any other kind. */
function groupByKind(documents: DocumentView[]) {
  const known = Object.keys(DOC_KIND_LABELS);
  const kinds = [...known.filter((kind) => documents.some((d) => d.kind === kind)), ...[...new Set(documents.map((d) => d.kind))].filter((kind) => !known.includes(kind))];
  return kinds.map((kind) => ({ kind, label: DOC_KIND_LABELS[kind] ?? humanise(kind), documents: documents.filter((d) => d.kind === kind) }));
}

/** Quote, agreement, insurance, manual, floor plan, order: each a link to the file in Drive. */
export function DocumentsPanel({ eventId, canEdit, documents, onChange }: { eventId: string; canEdit: boolean; documents: DocumentView[]; onChange: () => void }) {
  const [kind, setKind] = useState("quote");
  const [filename, setFilename] = useState("");
  const [url, setUrl] = useState("");
  const [tried, setTried] = useState(false);
  const [archiving, setArchiving] = useState<string | null>(null);
  const run = async (work: () => Promise<unknown>) => {
    try {
      await work();
      onChange();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save.");
    }
  };
  const nameProblem = !filename.trim() ? "Give the file a name" : null;
  const linkProblem = !url.trim() ? "Paste the Drive link" : !isHttpsLink(url) ? "The link must start with https://, like https://drive.google.com/..." : null;
  const attach = () => {
    setTried(true);
    if (nameProblem || linkProblem) return;
    void run(async () => { await linkEventDocument(eventId, { kind: kind as "quote", filename: filename.trim(), url: url.trim() }); setFilename(""); setUrl(""); setTried(false); });
  };
  return (
    <Card data-tour="event-documents" className="min-w-0">
      <CardHeader title="Documents" actions={documents.length ? <span className="text-xs text-fg-muted">{documents.length === 1 ? "1 document" : `${documents.length} documents`}</span> : undefined} />
      <CardBody className="space-y-4">
        {documents.length === 0 ? <p className="text-sm text-fg-muted">No documents attached yet. {canEdit ? "Attach a quote, agreement, insurance paper, manual, floor plan or order with the form below." : ""}</p> : null}
        {groupByKind(documents).map((group) => (
          <section key={group.kind} aria-label={group.label} className="space-y-2">
            <h3 className="text-xs font-medium uppercase tracking-wide text-fg-muted">{group.label} ({group.documents.length})</h3>
            {group.documents.map((raw) => {
              const document = { ...raw, kind: DOC_KIND_LABELS[raw.kind] ? raw.kind : humanise(raw.kind) };
              const when = addedOn(document.created_at);
              return (
                <div key={document.id} data-testid="document-row" className="flex flex-col gap-1.5 text-sm sm:flex-row sm:items-start sm:justify-between sm:gap-3">
                  <div className="min-w-0 flex-1 break-words [overflow-wrap:anywhere]">
                    <span><span className="text-fg-muted">{DOC_KIND_LABELS[document.kind] ?? document.kind}:</span> {document.url ? <a className="text-accent hover:underline" href={document.url} target="_blank" rel="noreferrer noopener">{document.filename}</a> : document.filename}</span>
                    {when || document.uploaded_by_name ? <p className="text-xs text-fg-muted">Added{when ? ` ${when}` : ""}{document.uploaded_by_name ? ` by ${document.uploaded_by_name}` : ""}</p> : null}
                  </div>
                  {canEdit ? (
                    archiving === document.id ? (
                      <div className="flex shrink-0 flex-wrap items-center gap-2">
                        <span className="text-xs text-fg-muted">Archive this document?</span>
                        <Button size="sm" variant="secondary" aria-label={`Yes, archive ${document.filename}`} onClick={() => run(async () => { await archiveEventDocument(eventId, document.id); setArchiving(null); })}>Yes, archive</Button>
                        <Button size="sm" variant="secondary" onClick={() => setArchiving(null)}>Keep</Button>
                      </div>
                    ) : (
                      <Button size="sm" variant="secondary" className="shrink-0 self-start whitespace-nowrap" aria-label={`Archive ${document.filename}`} onClick={() => setArchiving(document.id)}>Archive</Button>
                    )
                  ) : null}
                </div>
              );
            })}
          </section>
        ))}
        {canEdit ? (
          <form className="flex flex-col gap-3 border-t border-line-subtle pt-3" noValidate onSubmit={(submitted) => { submitted.preventDefault(); attach(); }}>
            <p className="text-sm font-medium text-fg">Attach a document</p>
            <Field label="Kind">
              <Select value={kind} onChange={(event) => setKind(event.target.value)}>
                <StatusOptions value={kind} map={DOC_KIND_LABELS} />
              </Select>
            </Field>
            <Field label="File name" error={tried ? nameProblem ?? undefined : undefined}>
              <Input placeholder="For example, Booth quote.pdf" value={filename} onChange={(event) => setFilename(event.target.value)} />
            </Field>
            <Field label="Drive link" hint="The share link to the file, starting with https://" error={tried ? linkProblem ?? undefined : undefined}>
              <Input inputMode="url" placeholder="https://drive.google.com/..." value={url} onChange={(event) => setUrl(event.target.value)} />
            </Field>
            <Button type="submit" size="sm" variant="primary" className="w-full sm:w-auto sm:self-start">Attach document</Button>
          </form>
        ) : null}
      </CardBody>
    </Card>
  );
}
