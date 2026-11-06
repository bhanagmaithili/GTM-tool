import { Paperclip } from "lucide-react";
import { useState } from "react";

import type { FeedbackAttachment } from "@/shared/api/generated/model";
import { AttachmentViewer } from "./AttachmentViewer";

/** What was attached to a piece of feedback: a paperclip and its count. Clicking opens the file, or the first of them. */
export function AttachmentStrip({ feedbackId, files }: { feedbackId: string; files: FeedbackAttachment[] }) {
  const [open, setOpen] = useState(false);
  if (!files.length) return null;
  return (
    <div>
      <button type="button" onClick={() => setOpen(true)} className="inline-flex items-center gap-1 rounded text-xs text-fg-muted hover:text-fg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
        <Paperclip aria-hidden className="size-3.5" />
        {files.length} {files.length === 1 ? "attachment" : "attachments"}
      </button>
      {open ? <AttachmentViewer feedbackId={feedbackId} files={files} start={0} onClose={() => setOpen(false)} /> : null}
    </div>
  );
}
