import { Film, Paperclip } from "lucide-react";
import { useState } from "react";

import type { FeedbackAttachment } from "@/shared/api/generated/model";
import { useAttachmentUrl } from "./attachments";
import { AttachmentViewer } from "./AttachmentViewer";

const SHOWN = 3;

function Thumbnail({ feedbackId, file, onOpen }: { feedbackId: string; file: FeedbackAttachment; onOpen: () => void }) {
  // A video has no preview: a play icon stands in. An image's small preview is fetched, and the file itself only when it's opened.
  const { url } = useAttachmentUrl(feedbackId, file.id, true, file.kind === "image" && file.has_thumbnail && !file.removed);
  return (
    <button
      type="button"
      onClick={onOpen}
      aria-label={`Open ${file.filename}`}
      className="grid size-12 shrink-0 place-items-center overflow-hidden rounded-md border border-line bg-surface-raised text-fg-muted hover:border-fg-subtle focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      {file.kind === "video" ? <Film aria-hidden className="size-5" /> : url ? <img src={url} alt="" className="size-full object-cover" /> : <Paperclip aria-hidden className="size-4" />}
    </button>
  );
}

/** What was attached to a piece of feedback: a paperclip and its count, up to three thumbnails, and +N for the rest. Clicking opens the viewer. */
export function AttachmentStrip({ feedbackId, files }: { feedbackId: string; files: FeedbackAttachment[] }) {
  const [at, setAt] = useState<number | null>(null);
  if (!files.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Attachments">
      <button type="button" onClick={() => setAt(0)} className="inline-flex items-center gap-1 rounded text-xs text-fg-muted hover:text-fg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
        <Paperclip aria-hidden className="size-3.5" />
        {files.length} {files.length === 1 ? "attachment" : "attachments"}
      </button>
      {files.slice(0, SHOWN).map((file, index) => (
        <Thumbnail key={file.id} feedbackId={feedbackId} file={file} onOpen={() => setAt(index)} />
      ))}
      {files.length > SHOWN ? (
        <button type="button" onClick={() => setAt(SHOWN)} className="grid size-12 place-items-center rounded-md border border-line text-xs font-medium text-fg-muted hover:border-fg-subtle focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
          +{files.length - SHOWN}
        </button>
      ) : null}
      {at !== null ? <AttachmentViewer feedbackId={feedbackId} files={files} start={at} onClose={() => setAt(null)} /> : null}
    </div>
  );
}
