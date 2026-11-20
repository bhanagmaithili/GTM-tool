import { useQueryClient } from "@tanstack/react-query";
import { CircleHelp, Plus } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";

import type { FaqIn, FaqPage, FaqRead } from "@/shared/api/generated/model";
import { addFaq, archiveFaq, editFaq, getGetFaqsQueryKey, useGetFaqs } from "@/shared/api/generated/faqs/faqs";
import { isApiError } from "@/shared/api/http";
import { Button, ErrorState, Skeleton, toast } from "@/shared/ui";
import type { SectionProps } from "@/features/settings/sectionProps";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";
import { FaqForm, WHERE_LABELS } from "./FaqForm";
import { SuggestionsTab } from "./SuggestionsTab";

/** When the daily step that finds suggestions last ran and what it found, so "why nothing new?" is answered here. */
function CheckedNote({ view }: { view: FaqPage }) {
  const checked = view.last_checked;
  const sources = checked?.sources ?? [];
  const counts = sources.map((source) => (source.error ? `${source.source} failed (${source.error})` : `${source.source} ${source.found}${source.note ? ` (${source.note})` : ""}`)).join(", ");
  const cut = sources.reduce((sum, source) => sum + (source.cut ?? 0), 0);
  const cutNote = cut > 0 ? ` ${cut} ${cut === 1 ? "call was" : "calls were"} cut at 40,000 characters.` : "";
  const reads = "It reads replies in connected, synced mailboxes and the transcripts of client meetings, once a day.";
  return (
    <p className="text-xs text-fg-muted" data-testid="faqs-last-checked">
      {checked
        ? `Last checked ${checked.on}: ${counts || (checked.error ? `failed (${checked.error})` : `found ${checked.found} new ${checked.found === 1 ? "suggestion" : "suggestions"}`)}.${cutNote} ${reads}`
        : `The daily check has not run yet. ${reads}`}
    </p>
  );
}

const EMPTY: FaqIn = { question: "", answer: "", product_area: "", motion: "", persona: "", workspace: "sales", reviewed: false };
const asInput = (faq: FaqRead): FaqIn => ({ question: faq.question, answer: faq.answer, product_area: faq.product_area ?? "", motion: faq.motion ?? "", persona: faq.persona ?? "", workspace: faq.workspace, reviewed: false });

/** The answers the team has approved, which the CRM gives to the agents that write messages, and the questions it suggests adding. */
export function FaqsSection({ canEdit }: SectionProps) {
  const queryClient = useQueryClient();
  const query = useGetFaqs();
  // The tab is in the address (?tab=suggestions), so a bell or My day item can open it and a reload keeps it.
  const [params, setParams] = useSearchParams();
  const tab: "approved" | "suggestions" = params.get("tab") === "suggestions" ? "suggestions" : "approved";
  const setTab = (next: "approved" | "suggestions") => setParams(next === "suggestions" ? { tab: next } : {}, { replace: true });
  const [editing, setEditing] = useState<string | "new" | null>(null);
  const [busy, setBusy] = useState(false);
  if (query.isLoading) return <Skeleton className="h-64" />;
  if (query.error || !query.data) return <ErrorState title="FAQs didn't load" />;
  const view = query.data;
  const editable = canEdit && view.can_edit;
  const run = async (task: () => Promise<FaqPage>, done: string) => {
    setBusy(true);
    try {
      queryClient.setQueryData(getGetFaqsQueryKey(), await task());
      setEditing(null);
      toast.success(done);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save that");
    } finally {
      setBusy(false);
    }
  };
  const pending = view.suggestions.length;
  return (
    <div className="flex flex-col gap-4" data-tour="faqs-page">
      <div className="flex gap-2" role="tablist">
        <Button size="sm" role="tab" aria-selected={tab === "approved"} variant={tab === "approved" ? "primary" : "ghost"} onClick={() => setTab("approved")}>
          Approved FAQs ({view.faqs.length})
        </Button>
        {editable ? (
          <Button size="sm" role="tab" aria-selected={tab === "suggestions"} variant={tab === "suggestions" ? "primary" : "ghost"} data-tour="faqs-suggestions-tab" onClick={() => setTab("suggestions")}>
            Suggestions ({pending})
          </Button>
        ) : null}
      </div>
      {tab === "suggestions" && editable ? (
        <>
          <CheckedNote view={view} />
          <SuggestionsTab view={view} busy={busy} run={run} />
        </>
      ) : (
        <SettingsCard
          tour="faqs-approved"
          title="Approved FAQs"
          icon={<CircleHelp aria-hidden className="size-4 text-fg-muted" />}
          description="What the CRM gives an agent when a message or a client's question matches. The agent adapts the answer and you still read every draft. Only approved FAQs are ever used."
          actions={editable ? <Button size="sm" variant="primary" onClick={() => setEditing("new")}><Plus aria-hidden className="size-4" /> Add FAQ</Button> : undefined}
        >
          {editing === "new" ? <FaqForm initial={EMPTY} saving={busy} saveLabel="Add FAQ" onCancel={() => setEditing(null)} onSave={(value) => void run(() => addFaq(value), "FAQ added")} /> : null}
          {view.faqs.length === 0 && editing !== "new" ? <p className="px-4 py-3 text-sm text-fg-muted">No FAQs yet.</p> : null}
          {view.faqs.map((faq) =>
            editing === faq.id ? (
              <FaqForm key={faq.id} initial={asInput(faq)} saving={busy} saveLabel="Save" onCancel={() => setEditing(null)} onSave={(value) => void run(() => editFaq(faq.id, value), "FAQ saved")} />
            ) : (
              <div key={faq.id} className="flex flex-wrap items-start justify-between gap-3 px-4 py-3">
                <div className="min-w-0 flex-1 basis-72">
                  <p className="text-sm font-medium text-fg">{faq.question}</p>
                  <p className="mt-0.5 whitespace-pre-wrap text-sm text-fg-muted">{faq.answer}</p>
                  <p className="mt-1 text-xs text-fg-muted">
                    {[faq.product_area, faq.motion, faq.persona].filter(Boolean).join(" · ") || "No tags"} · {WHERE_LABELS[faq.workspace]} · used {faq.use_count} times
                    {faq.approved_by ? ` · approved by ${faq.approved_by}` : ""}
                  </p>
                </div>
                {editable ? (
                  <div className="flex gap-2">
                    <Button size="sm" variant="ghost" onClick={() => setEditing(faq.id)}>Edit</Button>
                    <Button size="sm" variant="ghost" disabled={busy} onClick={() => void run(() => archiveFaq(faq.id), "FAQ archived")}>Archive</Button>
                  </div>
                ) : null}
              </div>
            ),
          )}
        </SettingsCard>
      )}
    </div>
  );
}
