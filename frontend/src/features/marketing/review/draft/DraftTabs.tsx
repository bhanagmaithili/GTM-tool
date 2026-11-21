import { useMemo, useState } from "react";

import { Button, Tabs, TabsContent, TabsList, TabsTrigger, Textarea } from "@/shared/ui";
import { DraftEditor } from "./DraftEditor";
import { DraftPreview } from "./DraftPreview";
import { parseDraft, serializeDraft } from "./parseDraft";
import { StructuredEditor } from "./StructuredEditor";
import { StructuredPreview } from "./StructuredPreview";
import { parseDoc } from "./structured";

/** Pages, articles and comparison pages have their own page layout; every other kind the agent writes as JSON (a case study, …) is read as titled parts. */
const PAGE_KINDS = ["page", "article", "comparison_page"];

/** The draft box: Preview first, then Edit (plain fields). A body that is not a JSON draft stays a plain text box. */
export function DraftTabs({ kind, value, onChange, canEdit, original, highlights, factNames, rival, rich = false }: { kind: string; value: string; onChange: (text: string) => void; canEdit: boolean; original?: string | null; highlights?: string[]; factNames?: Record<string, string>; rival?: string | null; rich?: boolean }) {
  const draft = useMemo(() => (PAGE_KINDS.includes(kind) ? parseDraft(value, rival ?? "") : null), [kind, value, rival]);
  const doc = useMemo(() => (draft ? null : parseDoc(value)), [draft, value]);
  const [tab, setTab] = useState("preview");
  if (!draft && !doc) return <Textarea rows={10} value={value} readOnly={!canEdit} className={canEdit ? undefined : "resize-none bg-surface-raised"} onChange={(event) => onChange(event.target.value)} />;
  return (
    <Tabs value={canEdit ? tab : "preview"} onValueChange={setTab}>
      <TabsList>
        <TabsTrigger value="preview">Preview</TabsTrigger>
        {canEdit ? <TabsTrigger value="edit">Edit</TabsTrigger> : null}
      </TabsList>
      <TabsContent value="preview">{draft ? <DraftPreview draft={draft} kind={kind} highlights={highlights} /> : <StructuredPreview doc={doc!} highlights={highlights} factNames={factNames} />}</TabsContent>
      {canEdit ? (
        <TabsContent value="edit">
          {draft ? <DraftEditor draft={draft} rich={rich} onChange={(next) => onChange(serializeDraft(next))} /> : <StructuredEditor doc={doc!} onChange={(next) => onChange(JSON.stringify(next, null, 2))} />}
        </TabsContent>
      ) : null}
      {canEdit && original && original !== value ? (
        <div className="mt-2">
          <Button onClick={() => onChange(original)}>Replace with the agent's original draft</Button>
        </div>
      ) : null}
    </Tabs>
  );
}
