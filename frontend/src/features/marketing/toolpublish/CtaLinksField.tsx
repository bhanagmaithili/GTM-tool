import { Field, Textarea } from "@/shared/ui";
import { CTA_LINKS_EXAMPLE, checkCtaLinks } from "./ctaLinks";

/** The Framer slot's 'Link for CTA button names' (admin): one text box holding a JSON object. A call to action's route name (demo_request) becomes a link only when it is listed here; nothing is guessed. Not a secret. */
export function CtaLinksField({ value, onChange }: { value: string; onChange: (next: string) => void }) {
  const problem = checkCtaLinks(value);
  return (
    <Field label="Link for CTA button names" error={problem ?? undefined} hint={`One JSON object. Each key is a button name the agent uses, each value a full https:// address, for example ${CTA_LINKS_EXAMPLE}. A name that is not listed stays plain words on the page.`}>
      <Textarea rows={3} value={value} onChange={(event) => onChange(event.target.value)} />
    </Field>
  );
}
