import { useState } from "react";

import { Button, Card, Textarea } from "@/shared/ui";
import { MAX_META, useDefaultMeta, useSaveDefaultMeta } from "./defaultMetaApi";
import { Notice } from "./Notice";

/** The exact refusal the audit gives while no text is saved (mock screen 6, said before it is run). */
export const NOT_SET = "Not set: the audit will not run until it is saved. Needs input: the site default meta description was not provided. The preflight shows what was sent. No paid run was made.";

function Form({ saved }: { saved: string }) {
  const save = useSaveDefaultMeta();
  const [text, setText] = useState(saved);
  const [said, setSaid] = useState<{ ok: boolean; text: string } | null>(null);
  const press = async () => {
    setSaid(null);
    try {
      const out = await save.mutateAsync(text);
      setText(out.text);
      setSaid({ ok: true, text: out.text ? "Saved." : "Cleared. The audit will not run until a text is saved." });
    } catch (error) {
      setSaid({ ok: false, text: error instanceof Error ? error.message : "That didn't go through. Nothing was saved." });
    }
  };
  return (
    <Card aria-label="Site default meta description" className="flex flex-col gap-3 p-4">
      <h2 className="text-base font-semibold">Site default meta description</h2>
      <p className="text-sm text-fg-muted">The description the site falls back to when a page has none. The audit is sent this text; without it the audit does not run. Only a marketing admin sees and saves it.</p>
      {saved ? <p className="break-words text-sm">{saved}</p> : <Notice tone="warn">{NOT_SET}</Notice>}
      <Textarea aria-label="Site default meta description text" rows={3} maxLength={MAX_META} value={text} onChange={(e) => setText(e.target.value)} />
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="primary" disabled={save.isPending || text === saved} onClick={() => void press()}>Save</Button>
        <span className="text-xs text-fg-muted" aria-live="polite">{text.length} / {MAX_META}</span>
      </div>
      {said ? <Notice tone={said.ok ? "ok" : "bad"}>{said.text}</Notice> : null}
    </Card>
  );
}

/** Shown only when the GET works (a marketing admin); a 403 or any error hides the card. */
export function SiteDefaultMetaCard() {
  const query = useDefaultMeta();
  if (!query.data) return null;
  return <Form key={query.data.text} saved={query.data.text} />;
}
