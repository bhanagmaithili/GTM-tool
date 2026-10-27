import { useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, Pencil } from "lucide-react";
import { useState } from "react";

import { getGetCallRecordingQueryKey, getListCallsQueryKey } from "@/shared/api/generated/calls/calls";
import type { Recording } from "@/shared/api/generated/model";
import { editTranscript } from "@/shared/api/legacyCalls";
import { Button, Textarea, toast } from "@/shared/ui";

/** The transcript, folded by default; whoever recorded it can fix what Whisper misheard. */
export function Transcript({ recording, defaultOpen = false }: { recording: Recording; defaultOpen?: boolean }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(defaultOpen);
  const [draft, setDraft] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  if (!recording.transcript) return null;

  const save = async () => {
    if (draft === null) return;
    setSaving(true);
    try {
      await editTranscript(recording.id, draft);
      setDraft(null);
      void queryClient.invalidateQueries({ queryKey: getGetCallRecordingQueryKey(recording.id) });
      void queryClient.invalidateQueries({ queryKey: getListCallsQueryKey() });
      toast.success("Transcript saved");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The transcript didn't save");
    } finally {
      setSaving(false);
    }
  };

  const words = recording.transcript.split(/\s+/).length;
  return (
    <div className="text-sm">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="inline-flex items-center gap-1 text-fg-muted hover:text-fg">
        {open ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
        Transcript · {words} words
      </button>
      {open && draft === null ? (
        <div className="mt-1.5 rounded-md border border-line bg-surface p-2.5">
          <p className="max-h-60 overflow-y-auto whitespace-pre-wrap text-fg">{recording.transcript}</p>
          {recording.mine ? (
            <Button size="sm" variant="ghost" className="mt-1.5" onClick={() => setDraft(recording.transcript ?? "")}>
              <Pencil /> Correct it
            </Button>
          ) : null}
        </div>
      ) : null}
      {open && draft !== null ? (
        <div className="mt-1.5 flex flex-col gap-2">
          <Textarea aria-label="Transcript" rows={8} value={draft} onChange={(event) => setDraft(event.target.value)} />
          <div className="flex gap-2">
            <Button size="sm" variant="primary" disabled={saving} onClick={() => void save()}>
              Save
            </Button>
            <Button size="sm" variant="ghost" disabled={saving} onClick={() => setDraft(null)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
