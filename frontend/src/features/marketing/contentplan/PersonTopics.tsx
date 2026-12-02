import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getAuthorVoice, putAuthorVoice } from "@/shared/api/generated/author-voice/author-voice";
import { ApiError } from "@/shared/api/http";
import { Button, Textarea } from "@/shared/ui";
import { type VoicePerson } from "./researchToolsApi";

const lines = (text: string) => [...new Set(text.split("\n").map((l) => l.trim()).filter(Boolean))].slice(0, 20);

/** What one person can naturally talk about (one topic a line). Saving replaces only their topics: their writing samples and notes are read first and sent back as they were. */
export function PersonTopics({ person }: { person: VoicePerson }) {
  const client = useQueryClient();
  const [text, setText] = useState(person.topics.join("\n"));
  const [note, setNote] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: async () => {
      const voice = await getAuthorVoice(person.id);
      return putAuthorVoice(person.id, { topics: lines(text), samples: voice.samples, notes: voice.notes });
    },
    onSuccess: () => { setNote("Saved."); void client.invalidateQueries({ queryKey: ["content-plan", "published"] }); },
    onError: (e) => setNote(e instanceof ApiError ? e.detail ?? e.message : "It could not be saved. Try again."),
  });
  return (
    <div className="flex flex-col gap-1">
      <label className="flex flex-col gap-1 text-xs font-medium">
        Topics {person.name} speaks on (one a line)
        <Textarea rows={3} value={text} onChange={(e) => { setText(e.target.value); setNote(null); }} />
      </label>
      <div className="flex items-center gap-2">
        <Button size="sm" variant="secondary" loading={save.isPending} onClick={() => save.mutate()}>Save topics</Button>
        {note ? <span role="status" className="text-xs text-fg-muted">{note}</span> : null}
      </div>
    </div>
  );
}
