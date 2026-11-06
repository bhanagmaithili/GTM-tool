import { ChevronLeft, ChevronRight, Download } from "lucide-react";
import { useState } from "react";

import type { FeedbackAttachment } from "@/shared/api/generated/model";
import { Button, Dialog } from "@/shared/ui";
import { megabytes, useAttachmentUrl } from "./attachments";

/** A screenshot full size, or a recording in a player, with next and previous across what's on the item. */
export function AttachmentViewer({ feedbackId, files, start, onClose }: { feedbackId: string; files: FeedbackAttachment[]; start: number; onClose: () => void }) {
  const [at, setAt] = useState(Math.min(start, files.length - 1));
  const file = files[at];
  const { url, failed } = useAttachmentUrl(feedbackId, file.id, false, !file.removed);
  return (
    <Dialog
      open
      onOpenChange={(next) => !next && onClose()}
      title={file.filename}
      description={`${at + 1} of ${files.length} · ${megabytes(file.size_bytes)}`}
      className="max-w-4xl"
      footer={
        <>
          {files.length > 1 ? (
            <>
              <Button variant="ghost" disabled={at === 0} onClick={() => setAt(at - 1)} aria-label="Previous">
                <ChevronLeft aria-hidden /> Previous
              </Button>
              <Button variant="ghost" disabled={at === files.length - 1} onClick={() => setAt(at + 1)} aria-label="Next">
                Next <ChevronRight aria-hidden />
              </Button>
            </>
          ) : null}
          {url ? (
            <Button asChild variant="secondary">
              <a href={url} download={file.filename}>
                <Download aria-hidden /> Download
              </a>
            </Button>
          ) : null}
        </>
      }
    >
      <div className="grid min-h-48 place-items-center">
        {file.removed ? (
          <p className="text-sm text-fg-muted">This was deleted 90 days after the task was finished.</p>
        ) : failed ? (
          <p className="text-sm text-fg-muted">It didn't load. Try again, or download it.</p>
        ) : !url ? (
          <p className="text-sm text-fg-muted">Loading…</p>
        ) : file.kind === "video" ? (
          <video key={file.id} controls src={url} aria-label={file.filename} className="max-h-[70vh] w-full rounded-md bg-black" />
        ) : (
          <img key={file.id} src={url} alt={file.filename} className="max-h-[70vh] max-w-full rounded-md object-contain" />
        )}
      </div>
    </Dialog>
  );
}
