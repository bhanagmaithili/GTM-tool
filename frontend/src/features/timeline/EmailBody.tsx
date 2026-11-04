import { useState } from "react";

import { splitQuoted } from "./emailText";

/** An email as the deal's Emails and Activity both show it: every word the sender wrote, with the quoted history one click away (spec 53.3). */
export function EmailBody({ body }: { body: string }) {
  const [open, setOpen] = useState(false);
  const { text, quoted } = splitQuoted(body);
  return (
    <div className="mt-2 rounded-lg bg-surface-raised px-3 py-2">
      <p className="text-sm break-words whitespace-pre-line text-fg">{text}</p>
      {quoted ? (
        <>
          <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="mt-1 text-xs font-medium text-accent hover:underline">
            {open ? "Hide earlier messages" : "Show earlier messages"}
          </button>
          {open ? <p className="mt-2 border-l-2 border-line pl-3 text-sm break-words whitespace-pre-line text-fg-muted">{quoted}</p> : null}
        </>
      ) : null}
    </div>
  );
}
