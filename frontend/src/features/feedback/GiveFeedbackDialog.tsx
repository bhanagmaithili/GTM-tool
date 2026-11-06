import { Mic, RotateCcw, Square, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";

import { attachToFeedback, sendFeedback } from "@/shared/api/generated/feedback/feedback";
import type { BodyAttachToFeedback, BodySendFeedback } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, Field, Textarea, toast } from "@/shared/ui";
import { useVoiceNote } from "@/features/sourcing/useVoiceNote";
import { thumbnailOf } from "./attachments";
import { AttachPicker } from "./AttachPicker";

function clock(seconds: number): string {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

/** Hear the take back before it goes. */
function useTakeUrl(take: Blob | null): string | null {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!take) {
      setUrl(null);
      return;
    }
    const made = URL.createObjectURL(take);
    setUrl(made);
    return () => URL.revokeObjectURL(made);
  }, [take]);
  return url;
}

/**
 * What's wrong, what's missing, typed or spoken, from any page. It stays mounted, so a slip of the mouse doesn't lose
 * what's been written or said: closing stops the microphone, and it's all still there when it opens again.
 */
export function GiveFeedbackDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { pathname, search } = useLocation();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const voice = useVoiceNote();
  const takeUrl = useTakeUrl(voice.note);
  const page = `${pathname}${search}`;
  const hasContent = Boolean(text.trim() || voice.note);

  const close = () => {
    if (busy) return;
    if (voice.recording) void voice.stop();
    onClose();
  };
  const discard = () => {
    setText("");
    setFiles([]);
    voice.clear();
    onClose();
  };
  const send = async () => {
    setBusy(true);
    try {
      // The client's type says string for an optional file, but it goes into FormData as the Blob it is.
      const sent = await sendFeedback({ page, text: text.trim() || undefined, audio: (voice.note ?? undefined) as unknown as BodySendFeedback["audio"] });
      // One file a request, so a big recording can't hold the others up. The feedback is in whatever happens to a file.
      const failed: string[] = [];
      for (const file of files) {
        try {
          const preview = await thumbnailOf(file);
          await attachToFeedback(sent.id, { file: file as unknown as BodyAttachToFeedback["file"], ...(preview ? { thumbnail: preview as unknown as BodyAttachToFeedback["thumbnail"] } : {}) });
        } catch (error) {
          failed.push(`${file.name}${isApiError(error) ? ` (${error.message})` : ""}`);
        }
      }
      if (failed.length) toast.error(`Your feedback is in, but ${failed.length === 1 ? "this file" : "these files"} didn't attach: ${failed.join(", ")}.`);
      else toast.success("Thanks. Your feedback is in.");
      discard();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't send. Try again.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !next && close()}
      title="Give feedback"
      description="What's wrong, what's missing, or what would help? Type it, record a voice note, or both. Screenshots and recordings help."
      footer={
        <>
          {hasContent ? (
            <Button variant="ghost" disabled={busy || voice.recording} onClick={discard}>
              Discard
            </Button>
          ) : null}
          <Button variant="primary" loading={busy} disabled={!hasContent || voice.recording} onClick={() => void send()}>
            Send
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Your feedback">
          <Textarea autoFocus rows={5} maxLength={10000} value={text} placeholder="The more specific, the quicker we can fix it." onChange={(event) => setText(event.target.value)} />
        </Field>
        <div className="flex flex-wrap items-center gap-2 text-xs text-fg-muted">
          {voice.recording ? (
            <>
              <Button size="sm" variant="primary" onClick={() => void voice.stop()}>
                <Square aria-hidden /> Stop
              </Button>
              <span role="status" className="text-danger tabular-nums">
                Recording {clock(voice.elapsed)}
              </span>
            </>
          ) : voice.note ? (
            <>
              {takeUrl ? <audio controls src={takeUrl} aria-label="Your voice note" className="h-9 w-full" /> : null}
              <Button size="sm" variant="ghost" onClick={() => void voice.start()}>
                <RotateCcw aria-hidden /> Record again
              </Button>
              <Button size="sm" variant="ghost" onClick={voice.clear}>
                <Trash2 aria-hidden /> Remove
              </Button>
            </>
          ) : (
            <Button size="sm" onClick={() => void voice.start()}>
              <Mic aria-hidden /> Record a voice note
            </Button>
          )}
          {voice.error ? <span className="basis-full text-danger">{voice.error}</span> : null}
        </div>
        <AttachPicker files={files} onChange={setFiles} disabled={busy} />
        {files.length && !hasContent ? <p className="text-xs text-fg-muted">Add a few words about what they show, then send.</p> : null}
        <p className="text-xs break-words text-fg-subtle">Your name and this page go with it: {page}</p>
      </div>
    </Dialog>
  );
}
