import { useState } from "react";

import { addMeetingNotes, markMeetingNoShow } from "@/shared/api/generated/deal-cycle/deal-cycle";
import { isApiError } from "@/shared/api/http";
import { uploadStageNoteAudio } from "@/shared/api/legacy";
import { Button, Dialog, Field, Textarea, toast } from "@/shared/ui";
import { VoiceCapture } from "@/features/sourcing/VoiceCapture";
import { useVoiceNote } from "@/features/sourcing/useVoiceNote";

/** No transcript was found: paste it, say what happened, or say it never happened (spec 33.6, 33.2). */
export function NotesDialog({ meetingId, title, onClose, onDone }: { meetingId: string; title: string; onClose: () => void; onDone: () => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const voice = useVoiceNote();
  const act = async (work: () => Promise<unknown>, done: string) => {
    setBusy(true);
    try {
      await work();
      toast.success(done);
      onDone();
      onClose();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    } finally {
      setBusy(false);
    }
  };
  const send = () =>
    act(async () => {
      if (voice.note) {
        const { audio_id: audioId } = await uploadStageNoteAudio(voice.note);
        await addMeetingNotes(meetingId, { audio_id: audioId });
      } else {
        await addMeetingNotes(meetingId, { text });
      }
    }, voice.note ? "Got it. It's being written out." : "Got it. The next steps are on their way.");
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !busy && onClose()}
      title={`No transcript found for ${title}`}
      description="Paste the transcript (Granola, Teams, Zoom), or tell us in a few lines what happened and what's next."
      footer={
        <>
          <Button variant="ghost" disabled={busy} data-tour="notes-no-show" onClick={() => void act(() => markMeetingNoShow(meetingId), "New times are being drafted")}>
            It didn't happen
          </Button>
          <Button variant="primary" disabled={busy || voice.recording || (!voice.note && text.trim().length < 10)} data-tour="notes-save" onClick={() => void send()}>
            Save
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="What happened, and what's next?">
          <Textarea data-tour="notes-text" rows={8} value={text} disabled={Boolean(voice.note) || voice.recording} onChange={(event) => setText(event.target.value)} />
        </Field>
        <VoiceCapture voice={voice} />
      </div>
    </Dialog>
  );
}
