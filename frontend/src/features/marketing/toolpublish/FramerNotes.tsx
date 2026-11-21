import { stamp } from "@/features/marketing/review/utcTime";
import { FRAMER_STATUS, sameWords } from "./labels";

type Shown = Record<string, unknown>;
const str = (value: unknown) => (typeof value === "string" ? value : "");

/**
 * The website (Framer) slot's own lines on a piece's tool card: where the draft is (the staging preview when the slot has one, else the Framer project), what
 * Framer says now, whether the FAQ was filled, and who makes it live. The CRM never makes a page live: a person does that in Framer, and the check sees it.
 */
export function FramerNotes({ state, details }: { state: string; details: Shown }) {
  const link = str(details.staging_url);
  const status = FRAMER_STATUS[str(details.framer)];
  const updated = str(details.updated_at);
  return (
    <>
      {state === "staged" ? (
        <p className="text-sm text-fg-muted">
          A draft is waiting in Framer. The person who takes pages live (the website owner) makes it live there; the CRM sees it go live by itself, every hour or when you press Refresh status, and marks the piece Posted. Nobody marks it posted by hand.
        </p>
      ) : null}
      {state === "staged" && link ? (
        <a className="break-all text-sm text-brand underline" href={link} target="_blank" rel="noreferrer">
          {str(details.staging_words) || "Open it in Framer"}
        </a>
      ) : null}
      {state === "staged" && status && !(link && sameWords(status, str(details.staging_words))) ? <p className="text-sm text-fg-muted">{status}</p> : null}
      {updated && stamp(updated) !== "—" ? <p className="text-sm text-fg-muted">Framer draft updated {stamp(updated)}</p> : null}
      {str(details.faq_note) ? <p className="text-sm text-fg-muted">{str(details.faq_note)}</p> : null}
      {state === "live" ? <p className="text-sm text-fg-muted">Live on the website. The time below is when the CRM's check first saw it live: Framer does not say when it was made live.</p> : null}
    </>
  );
}
