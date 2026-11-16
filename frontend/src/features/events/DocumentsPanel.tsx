import { useState } from "react";

import { archiveEventDocument, linkEventDocument } from "@/shared/api/generated/events/events";
import type { DocumentView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Card, CardBody, CardHeader, Input, Select, toast } from "@/shared/ui";
import { DOC_KIND_LABELS } from "./labels";

/** Quote, agreement, insurance, manual, floor plan: each a link to the file in Drive. */
export function DocumentsPanel({ eventId, canEdit, documents, onChange }: { eventId: string; canEdit: boolean; documents: DocumentView[]; onChange: () => void }) {
  const [kind, setKind] = useState("quote");
  const [filename, setFilename] = useState("");
  const [url, setUrl] = useState("");
  const run = async (work: () => Promise<unknown>) => {
    try {
      await work();
      onChange();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save.");
    }
  };
  return (
    <Card data-tour="event-documents">
      <CardHeader title="Documents" />
      <CardBody className="space-y-2">
        {documents.length === 0 ? <p className="text-sm text-fg-muted">No documents attached.</p> : null}
        {documents.map((document) => (
          <div key={document.id} className="flex items-start justify-between gap-2 text-sm">
            <span className="min-w-0 break-words [overflow-wrap:anywhere]"><span className="text-fg-muted">{DOC_KIND_LABELS[document.kind] ?? document.kind}:</span> {document.url ? <a className="text-accent hover:underline" href={document.url} target="_blank" rel="noreferrer noopener">{document.filename}</a> : document.filename}</span>
            {canEdit ? <Button size="sm" variant="ghost" className="shrink-0" onClick={() => run(() => archiveEventDocument(eventId, document.id))}>Remove</Button> : null}
          </div>
        ))}
        {canEdit ? (
          <div className="flex flex-wrap items-center gap-2 border-t border-line-subtle pt-3">
            <Select aria-label="Kind" value={kind} onChange={(event) => setKind(event.target.value)} className="w-36">
              {Object.entries(DOC_KIND_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </Select>
            <Input aria-label="File name" placeholder="File name" value={filename} onChange={(event) => setFilename(event.target.value)} className="w-48" />
            <Input aria-label="Drive link" placeholder="Drive link (https)" value={url} onChange={(event) => setUrl(event.target.value)} className="w-64" />
            <Button size="sm" variant="primary" disabled={!filename.trim() || !url.trim()} onClick={() => run(async () => { await linkEventDocument(eventId, { kind: kind as "quote", filename, url }); setFilename(""); setUrl(""); })}>Attach</Button>
          </div>
        ) : null}
      </CardBody>
    </Card>
  );
}
