import { Paperclip, Plus, X } from "lucide-react";
import { useRef, useState } from "react";

import { useListDealDocuments } from "@/shared/api/generated/deals/deals";
import type { CycleAttachment } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { uploadDealDocument } from "@/shared/api/legacyWork";
import { Button, Popover, PopoverContent, PopoverTrigger, toast } from "@/shared/ui";

const MAX_BYTES = 25 * 1024 * 1024; // the same cap as the deal's files, and Gmail's own

/** The attachments of a draft being edited: take one off, upload a file, or pick one from the deal's files. What's listed is exactly what goes. */
export function EditAttachments({ dealId, value, onChange, disabled }: { dealId: string; value: CycleAttachment[]; onChange: (next: CycleAttachment[]) => void; disabled?: boolean }) {
  const input = useRef<HTMLInputElement>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const files = useListDealDocuments(dealId, { archived: false }, { query: { enabled: open } });
  const listed = new Set(value.map((item) => item.document_id).filter(Boolean));
  const pickable = (files.data ?? []).filter((doc) => !listed.has(doc.id) && !doc.archived_at && !doc.opens_from_gmail);
  const add = (id: string, name: string, url = "") => onChange([...value, { name, url, reason: "Added by you", document_id: id }]);

  const upload = async (file: File | undefined) => {
    if (!file) return;
    if (file.size > MAX_BYTES) {
      toast.error(`${file.name} is over 25 MB`);
      return;
    }
    setBusy(true);
    try {
      const made = await uploadDealDocument(dealId, file);
      if (!listed.has(made.id)) add(made.id, file.name);
    } catch (error) {
      toast.error(isApiError(error) || error instanceof Error ? error.message : "The upload didn't work");
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  };

  return (
    <div className="flex flex-col gap-1.5 text-xs" data-tour="cycle-edit-attachments">
      <p className="font-medium text-fg">Attached</p>
      {value.length ? (
        <ul className="flex flex-col gap-1">
          {value.map((item) => (
            <li key={item.document_id ?? item.url} className="flex min-w-0 items-center gap-2">
              <Paperclip aria-hidden className="size-3.5 shrink-0 text-fg-muted" />
              <span className="min-w-0 flex-1 break-words text-fg">{item.name}</span>
              <Button size="icon-sm" variant="ghost" aria-label={`Remove ${item.name}`} disabled={disabled} onClick={() => onChange(value.filter((one) => one !== item))}>
                <X aria-hidden className="size-3.5" />
              </Button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-fg-muted">Nothing attached.</p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <input ref={input} type="file" className="sr-only" aria-label="Choose a file to attach" onChange={(event) => void upload(event.target.files?.[0])} />
        <Button size="sm" variant="ghost" disabled={disabled || busy} onClick={() => input.current?.click()}>
          <Plus aria-hidden className="size-3.5" /> {busy ? "Uploading…" : "Upload a file"}
        </Button>
        <Popover open={open} onOpenChange={setOpen}>
          <PopoverTrigger asChild>
            <Button size="sm" variant="ghost" disabled={disabled}>
              <Paperclip aria-hidden className="size-3.5" /> From the deal's files
            </Button>
          </PopoverTrigger>
          <PopoverContent align="start" className="flex w-80 max-w-[calc(100vw-2rem)] flex-col gap-1 p-2 text-sm">
            {files.isLoading ? <p className="px-1 text-fg-muted">Loading…</p> : null}
            {!files.isLoading && !pickable.length ? <p className="px-1 text-fg-muted">No other files on this deal.</p> : null}
            <ul className="flex max-h-56 flex-col overflow-y-auto">
              {pickable.map((doc) => (
                <li key={doc.id}>
                  <button
                    type="button"
                    className="w-full break-words rounded px-2 py-1.5 text-left hover:bg-surface-overlay"
                    onClick={() => {
                      add(doc.id, doc.filename, doc.drive_link ?? "");
                      setOpen(false);
                    }}
                  >
                    {doc.filename}
                  </button>
                </li>
              ))}
            </ul>
          </PopoverContent>
        </Popover>
      </div>
    </div>
  );
}
