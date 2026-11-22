import { useState } from "react";

import { Button, Dialog, Tag, toast } from "@/shared/ui";
import { whenText } from "./whenText";
import { type BrevoDraft, useMakeBrevoDraft } from "./publishApi";

const say = (error: unknown) => toast.error(error instanceof Error ? error.message : "That didn't go through. Nothing was changed in Brevo.");

function Line({ label, value }: { label: string; value: string }) {
  return (
    <>
      <dt className="text-fg-muted">{label}</dt>
      <dd className="break-words">{value}</dd>
    </>
  );
}

/** A newsletter's Brevo draft, made from the agent's package. DRAFT ONLY: the CRM never sends, schedules or changes a campaign's status, and a second press updates the same draft. Asks first. */
export function BrevoDraftBlock({ pieceId, brevo }: { pieceId: string; brevo: BrevoDraft }) {
  const make = useMakeBrevoDraft();
  const [asking, setAsking] = useState(false);
  const made = brevo.campaign_id !== null;
  const label = made ? "Update the Brevo draft" : "Create the Brevo draft";
  const press = async () => {
    setAsking(false);
    try {
      await make.mutateAsync({ pieceId });
      toast.success(made ? "Brevo draft updated. Nothing was sent." : "Brevo draft created. Nothing was sent.");
    } catch (error) {
      say(error);
    }
  };
  return (
    <section aria-label="Brevo draft" className="flex flex-col gap-3 rounded-md border border-line p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold">Brevo draft</h3>
        {brevo.status_text ? <Tag color="green">{brevo.status_text}</Tag> : null}
      </div>
      <dl className="grid grid-cols-[7rem_1fr] gap-y-1 text-sm">
        {brevo.subject ? <Line label="Subject" value={brevo.subject} /> : null}
        {brevo.preheader ? <Line label="Preheader" value={brevo.preheader} /> : null}
        {brevo.sender ? <Line label="Sender" value={brevo.sender} /> : null}
        {brevo.list_ids.length ? <Line label="List" value={brevo.list_ids.join(", ")} /> : null}
        {brevo.link ? <Line label="Tracked link" value={brevo.link} /> : null}
        {made ? <Line label="Brevo campaign" value={`#${brevo.campaign_id}`} /> : null}
        {made && brevo.made_at ? <Line label="Made" value={whenText(brevo.made_at)} /> : null}
        {made && brevo.updated_at && brevo.updated_at !== brevo.made_at ? <Line label="Updated" value={whenText(brevo.updated_at)} /> : null}
      </dl>
      {made && brevo.campaign_url ? (
        <a className="text-sm text-brand underline" href={brevo.campaign_url} target="_blank" rel="noreferrer">
          Open it in Brevo
        </a>
      ) : null}
      {brevo.reason ? <p className="text-sm text-fg-muted">{brevo.reason}</p> : null}
      <div>
        <Button variant="primary" disabled={!brevo.can_create || make.isPending} onClick={() => setAsking(true)}>
          {label}
        </Button>
      </div>
      <p className="text-xs text-fg-muted">A person sends it from Brevo. The CRM never sends, schedules or changes a campaign.</p>
      {asking ? (
        <Dialog
          open
          onOpenChange={(open) => !open && setAsking(false)}
          title={label}
          description={made ? "This updates the DRAFT in Brevo with the latest package. Nothing is sent." : "This creates a DRAFT in Brevo. Nothing is sent."}
          footer={
            <>
              <Button onClick={() => setAsking(false)}>Cancel</Button>
              <Button variant="primary" onClick={() => void press()}>
                {label}
              </Button>
            </>
          }
        >
          <p className="text-sm text-fg-muted">It affects this one newsletter only. You send it yourself from Brevo.</p>
        </Dialog>
      ) : null}
    </section>
  );
}
