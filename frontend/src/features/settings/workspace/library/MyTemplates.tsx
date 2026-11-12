import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import type { TemplateView } from "@/shared/api/generated/model";
import { getGetMyTemplatesQueryKey, saveMyTemplate, useGetMyTemplates } from "@/shared/api/generated/sales-library/sales-library";
import { isApiError } from "@/shared/api/http";
import { Badge, Button, ErrorState, Skeleton, Switch, Textarea, toast } from "@/shared/ui";

const MAX = 4000;

/** One kind of message: the team's default, the rep's own wording, and which of the two the writer follows. */
function Row({ row, readOnly }: { row: TemplateView; readOnly: boolean }) {
  const queryClient = useQueryClient();
  const [text, setText] = useState(row.text);
  const [personalized, setPersonalized] = useState(row.personalized);
  const [busy, setBusy] = useState(false);
  const dirty = text !== row.text || personalized !== row.personalized;
  const empty = !text.trim();
  const save = async () => {
    setBusy(true);
    try {
      queryClient.setQueryData(getGetMyTemplatesQueryKey(), await saveMyTemplate(row.kind, { text, personalized: personalized && !empty }));
      toast.success(personalized && !empty ? `${row.title}: written in your wording from now on` : `${row.title}: saved. The default is used.`);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    } finally {
      setBusy(false);
    }
  };
  return (
    <li className="flex flex-col gap-2 px-4 py-3" data-tour={`my-template-${row.kind}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="min-w-0 flex-1 basis-56">
          <span className="block text-sm font-medium break-words text-fg">{row.title}</span>
          <span className="block text-xs break-words text-fg-muted">{row.purpose}</span>
        </span>
        <span className="flex items-center gap-2 text-xs text-fg-muted">
          <Badge tone={row.personalized ? "success" : "neutral"}>{row.personalized ? "Personalized" : "Default"}</Badge>
          <Switch checked={personalized && !empty} disabled={readOnly || busy || empty} label={`Personalized: ${row.title}`} onChange={setPersonalized} />
        </span>
      </div>
      <details className="text-xs text-fg-muted">
        <summary className="cursor-pointer select-none">The team's default</summary>
        <p className="mt-1 border-l-2 border-line pl-2.5 break-words whitespace-pre-wrap">{row.default_text || "No written default for this one: the assistant answers from the conversation."}</p>
      </details>
      <Textarea
        aria-label={`My wording: ${row.title}`}
        rows={4}
        maxLength={MAX}
        disabled={readOnly || busy}
        value={text}
        placeholder="Your own wording for this kind of message. Write it as you would send it; the writer fills it in for each person and deal."
        onChange={(event) => setText(event.target.value)}
      />
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs text-fg-subtle">{empty ? "Write your wording to switch Personalized on." : personalized ? "On: drafts of this kind that you send follow your wording." : "Off: the team's default is used. Your wording is kept."}</span>
        {dirty && !readOnly ? (
          <Button size="sm" variant="primary" loading={busy} onClick={() => void save()}>
            Save
          </Button>
        ) : null}
      </div>
    </li>
  );
}

/** Sales Library > My templates (Rakesh, 12 Nov): each rep's own wording per kind of deal-cycle email and campaign reply, Default or Personalized. */
export function MyTemplates({ readOnly }: { readOnly: boolean }) {
  const query = useGetMyTemplates();
  if (query.isLoading) return <Skeleton className="m-4 h-40" />;
  if (query.error || !query.data) return <ErrorState title="Your templates didn't load" />;
  return (
    <div data-tour="my-templates-list">
      <p className="px-4 pt-3 text-sm text-fg-muted">
        Your own wording for the emails you send on a deal and for replies in your campaigns. Switch Personalized on for a kind and its drafts follow your wording; off, they follow the team's default. To change one email only, edit it on its card. For
        campaign steps, make your own campaign in Sequences (New sequence, or Duplicate a shared one).
      </p>
      <ul className="divide-y divide-line-subtle">
        {query.data.templates.map((row) => (
          <Row key={`${row.kind}:${row.text}:${row.personalized}`} row={row} readOnly={readOnly} />
        ))}
      </ul>
    </div>
  );
}
