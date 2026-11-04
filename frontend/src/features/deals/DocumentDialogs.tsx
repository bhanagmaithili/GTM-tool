import { Download } from "lucide-react";
import { useState } from "react";

import type { DealDocument } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input } from "@/shared/ui";
import { driveFileId } from "./driveLink";

/** Paste a Drive share link: nothing is copied, and Drive's own sharing decides who can open it. */
export function DriveLinkDialog({ open, busy, onOpenChange, onLink }: { open: boolean; busy: boolean; onOpenChange: (open: boolean) => void; onLink: (id: string, name: string, link: string) => Promise<boolean> }) {
  const [drive, setDrive] = useState({ link: "", name: "" });
  const id = driveFileId(drive.link);
  const link = async () => {
    if (id && (await onLink(id, drive.name.trim() || "Drive file", drive.link.trim()))) setDrive({ link: "", name: "" });
  };
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Link a Drive file"
      description="Paste the file's share link. Nothing is copied; Drive's own sharing decides who can open it."
      footer={
        <Button variant="primary" disabled={!id} loading={busy} onClick={() => void link()}>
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
  );
}

/** A PDF, image or plain text file shown in place; anything else downloads instead. */
export function PreviewDialog({ doc, url, onClose, onSave }: { doc: DealDocument; url: string; onClose: () => void; onSave: () => void }) {
  return (
    <Dialog
      open
      onOpenChange={(next) => !next && onClose()}
      title={doc.filename}
      className="w-[min(60rem,calc(100vw-2rem))]"
      footer={
        <Button onClick={onSave}>
          <Download /> Download
        </Button>
      }
    >
      {(doc.content_type ?? "").startsWith("image/") ? (
        <img src={url} alt={doc.filename} className="max-h-[70vh] w-full object-contain" />
      ) : (
        <iframe src={url} title={doc.filename} className="h-[70vh] w-full rounded-md border border-line" />
      )}
    </Dialog>
  );
}
