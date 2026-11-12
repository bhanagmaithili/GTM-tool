import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useLocation } from "react-router-dom";

import type { TemplateView } from "@/shared/api/generated/model";
import { getGetMyTemplatesQueryKey, saveMyTemplate, useGetMyTemplates } from "@/shared/api/generated/sales-library/sales-library";
import { isApiError } from "@/shared/api/http";
import { Badge, Button, ErrorState, SearchInput, Skeleton, Switch, Textarea, toast } from "@/shared/ui";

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

const has = (row: TemplateView, words: string[]) => {
  const all = `${row.title} ${row.purpose} ${row.group} ${row.text}`.toLowerCase();
  return words.every((word) => all.includes(word));
};

/** Sales Library > My templates (Rakesh, 12 Nov): each rep's own wording per kind of deal-cycle email, document and reply, Default or Personalized.
 * Listed by the stage of a deal, with a search over the kind, what it's for and the rep's own words. Campaign steps aren't here: those are the rep's own campaign, in Sequences. */
export function MyTemplates({ readOnly }: { readOnly: boolean }) {
  const query = useGetMyTemplates();
  const [search, setSearch] = useState("");
  const partner = useLocation().pathname.startsWith("/partners");
  if (query.isLoading) return <Skeleton className="m-4 h-40" />;
  if (query.error || !query.data) return <ErrorState title="Your templates didn't load" />;
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = query.data.templates.filter((row) => has(row, words));
  const groups = [...new Set(shown.map((row) => row.group))];
  return (
    <div data-tour="my-templates-list">
      <div className="flex flex-col gap-2 px-4 pt-3">
        <p className="text-sm text-fg-muted">
          Your own wording for what you send through a deal's life: the emails around the first meeting, the follow-up and minutes after a meeting, the documents you send, and your replies. Switch Personalized on for a kind and its drafts follow your
          wording; off, they follow the team's default. To change one email only, edit it on its card.
        </p>
        <p className="text-sm text-fg" data-tour="my-templates-sequences">
          Campaign step templates:{" "}
          <Link to={partner ? "/partners/sequences" : "/sequences"} className="font-medium text-accent hover:underline">
            Sequences &gt; your campaign
          </Link>
          . Make your own with New sequence, or Duplicate a shared one, and write each step there.
        </p>
        <SearchInput aria-label="Search my templates" placeholder="Search by kind, what it's for, or your own words" value={search} onChange={setSearch} className="max-w-md" />
      </div>
      {shown.length ? (
        groups.map((group) => (
          <section key={group} aria-label={group}>
            <h3 className="px-4 pt-4 pb-1 text-xs font-semibold tracking-wide text-fg-muted uppercase">{group}</h3>
            <ul className="divide-y divide-line-subtle">
              {shown
                .filter((row) => row.group === group)
                .map((row) => (
                  <Row key={`${row.kind}:${row.text}:${row.personalized}`} row={row} readOnly={readOnly} />
                ))}
            </ul>
          </section>
        ))
      ) : (
        <p className="px-4 py-6 text-sm text-fg-muted">Nothing matches "{search}".</p>
      )}
    </div>
  );
}
