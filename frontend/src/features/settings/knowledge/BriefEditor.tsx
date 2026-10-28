import { useState } from "react";

import { estimateKnowledgeSummary, setKnowledgeBrief, summariseKnowledgeSource } from "@/shared/api/generated/knowledge/knowledge";
import type { KnowledgeSourceDetail } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatNumber } from "@/shared/lib/format";
import { Button, Tag, Textarea, toast } from "@/shared/ui";
import { briefState } from "./knowledge";

const BY = { text: "the document itself", claude: "Claude", person: "a person" } as const;

function usd(value: number): string {
  return value < 0.01 ? "under a cent" : `about $${value.toFixed(2)}`;
}

interface Props {
  source: KnowledgeSourceDetail;
  canEdit: boolean;
  directLimit: number;
  onSaved: () => Promise<unknown>;
}

/** What Zippy keeps in mind from a source: the text itself when it's short, a Claude summary (paid, on request) or notes written by hand.
 * Keyed by the source's last change, so it starts again from the saved notes after every save. */
export function BriefEditor({ source, canEdit, directLimit, onSaved }: Props) {
  const [draft, setDraft] = useState(source.brief ?? "");
  const [busy, setBusy] = useState<"save" | "summarise" | null>(null);
  const state = briefState(source);
  const dirty = draft.trim() !== (source.brief ?? "").trim();

  const run = async (kind: "save" | "summarise", work: () => Promise<string | null>) => {
    setBusy(kind);
    try {
      const done = await work();
      if (done) {
        toast.success(done);
        await onSaved();
      }
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't go through");
    } finally {
      setBusy(null);
    }
  };
  const save = () => run("save", async () => (await setKnowledgeBrief(source.id, { brief: draft }), "Zippy's notes saved"));
  const summarise = () =>
    run("summarise", async () => {
      const cost = await estimateKnowledgeSummary(source.id);
      const ok = window.confirm(
        `Have Claude write the notes from ${formatNumber(source.words)} words? It costs ${usd(cost.usd)} (${cost.model}) and counts toward your Zippy allowance.` +
          (source.brief_by === "person" ? " It replaces the notes written by hand." : ""),
      );
      if (!ok) return null;
      const updated = await summariseKnowledgeSource(source.id);
      return updated.has_brief ? "Claude wrote Zippy's notes" : null;
    });

  return (
    <section className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-medium text-fg">What Zippy keeps in mind</h3>
        {source.mode === "always" ? <Tag color={state.color}>{state.label}</Tag> : <Tag>Only searched</Tag>}
        {source.brief_by ? <span className="text-xs text-fg-subtle">Written by {BY[source.brief_by]}</span> : null}
      </div>
      <p className="text-xs text-fg-muted">
        {source.mode === "always"
          ? `Zippy reads these notes before every answer. A source up to ${formatNumber(directLimit)} characters is its own notes; a longer one needs a summary.`
          : "This source is only searched, so these notes aren't read on every answer. Switch it to Always in mind to use them."}
        {source.brief_stale ? " The document changed since these notes were written." : ""}
      </p>
      <Textarea
        aria-label="Zippy's notes from this source"
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        rows={8}
        readOnly={!canEdit}
        placeholder={canEdit ? "Write the rules and numbers reps must always follow, or have Claude summarise the document." : "No notes yet."}
      />
      {canEdit ? (
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="secondary" disabled={!dirty || busy !== null} loading={busy === "save"} onClick={() => void save()}>
            Save notes
          </Button>
          <Button size="sm" variant="ghost" disabled={!source.words || busy !== null} loading={busy === "summarise"} onClick={() => void summarise()}>
            {source.brief_by === "claude" ? "Summarise again" : "Summarise with Claude"}
          </Button>
        </div>
      ) : null}
    </section>
  );
}
