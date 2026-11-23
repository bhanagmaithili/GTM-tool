import { Button, Field, Input, Textarea } from "@/shared/ui";
import { RichTextField } from "@/features/marketing/pieces/RichTextField";
import { type Draft } from "./parseDraft";

const TITLE_MAX = 60;
const DESC_MAX = 160;
const FAQ_MAX = 5;

/** Plain fields for the draft: change a field and the structured draft underneath changes with it. */
export function DraftEditor({ draft, onChange, rich = false }: { draft: Draft; onChange: (next: Draft) => void; rich?: boolean }) {
  const set = <K extends keyof Draft>(key: K, value: Draft[K]) => onChange({ ...draft, [key]: value });
  const move = (index: number, by: -1 | 1) => {
    const next = draft.sections.slice();
    const [item] = next.splice(index, 1);
    next.splice(index + by, 0, item);
    set("sections", next);
  };
  return (
    <div className="flex flex-col gap-3">
      <Field label="Headline (H1)">
        <Input value={draft.h1} onChange={(event) => set("h1", event.target.value)} />
      </Field>
      <Field label="Answer first">
        {rich ? <RichTextField compact label="Answer first" value={draft.answerFirst} onChange={(text) => set("answerFirst", text)} /> : <Textarea rows={3} value={draft.answerFirst} onChange={(event) => set("answerFirst", event.target.value)} />}
      </Field>
      {draft.sections.map((section, index) => (
        <fieldset key={index} className="flex flex-col gap-2 rounded-md border border-border-subtle p-3">
          <legend className="px-1 text-xs text-fg-muted">Section {index + 1}</legend>
          <Input aria-label={`Section ${index + 1} heading`} value={section.heading} onChange={(event) => set("sections", draft.sections.map((s, i) => (i === index ? { ...s, heading: event.target.value } : s)))} />
          {rich ? (
            <RichTextField compact label={`Section ${index + 1} text`} value={section.body} onChange={(text) => set("sections", draft.sections.map((s, i) => (i === index ? { ...s, body: text } : s)))} />
          ) : (
            <Textarea aria-label={`Section ${index + 1} text`} rows={5} value={section.body} onChange={(event) => set("sections", draft.sections.map((s, i) => (i === index ? { ...s, body: event.target.value } : s)))} />
          )}
          <div className="flex gap-2">
            <Button disabled={index === 0} onClick={() => move(index, -1)}>
              Move up
            </Button>
            <Button disabled={index === draft.sections.length - 1} onClick={() => move(index, 1)}>
              Move down
            </Button>
            <Button onClick={() => set("sections", draft.sections.filter((_, i) => i !== index))}>Remove section</Button>
          </div>
        </fieldset>
      ))}
      <div>
        <Button onClick={() => set("sections", [...draft.sections, { heading: "", body: "", raw: {} }])}>Add a section</Button>
      </div>
      {draft.faq.map((item, index) => (
        <fieldset key={index} className="flex flex-col gap-2 rounded-md border border-border-subtle p-3">
          <legend className="px-1 text-xs text-fg-muted">Question {index + 1}</legend>
          <Input aria-label={`Question ${index + 1}`} value={item.q} onChange={(event) => set("faq", draft.faq.map((f, i) => (i === index ? { ...f, q: event.target.value } : f)))} />
          {rich ? (
            <RichTextField label={`Answer ${index + 1}`} value={item.a} onChange={(text) => set("faq", draft.faq.map((f, i) => (i === index ? { ...f, a: text } : f)))} />
          ) : (
            <Textarea aria-label={`Answer ${index + 1}`} rows={3} value={item.a} onChange={(event) => set("faq", draft.faq.map((f, i) => (i === index ? { ...f, a: event.target.value } : f)))} />
          )}
          <div>
            <Button onClick={() => set("faq", draft.faq.filter((_, i) => i !== index))}>Remove question</Button>
          </div>
        </fieldset>
      ))}
      <div>
        <Button disabled={draft.faq.length >= FAQ_MAX} onClick={() => set("faq", [...draft.faq, { q: "", a: "", raw: {} }])}>
          Add a question
        </Button>
        {draft.faq.length >= FAQ_MAX ? <span className="ml-2 text-sm text-fg-muted">Up to {FAQ_MAX} questions.</span> : null}
      </div>
      <Field label="Call to action">
        <Input value={draft.cta} onChange={(event) => set("cta", event.target.value)} />
      </Field>
      <Field label="Search title" hint={`${draft.metaTitle.length} of ${TITLE_MAX} characters`} error={draft.metaTitle.length > TITLE_MAX ? `${draft.metaTitle.length} of ${TITLE_MAX} characters` : undefined}>
        <Input value={draft.metaTitle} onChange={(event) => set("metaTitle", event.target.value)} />
      </Field>
      <Field label="Search description" hint={`${draft.metaDescription.length} of ${DESC_MAX} characters`} error={draft.metaDescription.length > DESC_MAX ? `${draft.metaDescription.length} of ${DESC_MAX} characters` : undefined}>
        <Textarea rows={2} value={draft.metaDescription} onChange={(event) => set("metaDescription", event.target.value)} />
      </Field>
      <Field label="Web address ending (slug)">
        <Input value={draft.slug} onChange={(event) => set("slug", event.target.value)} />
      </Field>
    </div>
  );
}
