import { useMemo, useState } from "react";

import { Button, Tabs, TabsContent, TabsList, TabsTrigger, Textarea } from "@/shared/ui";
import { DraftEditor } from "./DraftEditor";
import { DraftPreview } from "./DraftPreview";
import { parseDraft, serializeDraft } from "./parseDraft";

/** The draft box for a page, article or comparison page: Preview first, then Edit (plain fields). A body that is not a JSON draft stays a plain text box. */
export function DraftTabs({ kind, value, onChange, canEdit, original, highlights }: { kind: string; value: string; onChange: (text: string) => void; canEdit: boolean; original?: string | null; highlights?: string[] }) {
  const draft = useMemo(() => parseDraft(value), [value]);
  const [tab, setTab] = useState("preview");
  if (!draft) return <Textarea rows={10} value={value} readOnly={!canEdit} className={canEdit ? undefined : "resize-none bg-surface-raised"} onChange={(event) => onChange(event.target.value)} />;
  return (
    <Tabs value={canEdit ? tab : "preview"} onValueChange={setTab}>
      <TabsList>
        <TabsTrigger value="preview">Preview</TabsTrigger>
        {canEdit ? <TabsTrigger value="edit">Edit</TabsTrigger> : null}
      </TabsList>
      <TabsContent value="preview">
        <DraftPreview draft={draft} kind={kind} highlights={highlights} />
      </TabsContent>
      {canEdit ? (
        <TabsContent value="edit">
          <DraftEditor draft={draft} onChange={(next) => onChange(serializeDraft(next))} />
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
