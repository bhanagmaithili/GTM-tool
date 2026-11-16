import { useState } from "react";

import type { LeadIn } from "@/shared/api/generated/model";
import { addLead } from "@/shared/api/generated/intake/intake";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, Field, Input, Select, Textarea, toast } from "@/shared/ui";
import { ATTRIBUTION_LABELS } from "./attribution";
import { ATTRIBUTION_FIELDS } from "./mapping";

const LEAD_TYPES: [string, string][] = [
  ["", "Not sure"],
  ["demo_request", "Demo request"],
  ["contact_sales", "Contact sales"],
  ["partnership", "Partnership"],
  ["content_download", "Content download"],
  ["event", "Event"],
];

const EMPTY: Record<string, string> = {
  lead_type: "",
  email: "",
  first_name: "",
  last_name: "",
  company: "",
  website: "",
  title: "",
  phone: "",
  country: "",
  linkedin_url: "",
  message: "",
  ...Object.fromEntries(ATTRIBUTION_FIELDS.map((key) => [key, ""])),
};

/** One lead typed in by hand, through the same path as an imported row; the same person already in the inbox is opened instead. */
export function AddLeadDialog({ onClose, onDone, onExisting }: { onClose: () => void; onDone: () => void; onExisting: (lead: { email: string; status: string | null | undefined }) => void }) {
  const [draft, setDraft] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (key: string) => (event: { target: { value: string } }) => setDraft((current) => ({ ...current, [key]: event.target.value }));
  const ready = draft.email.trim(); // an email is enough: a content download often brings nothing else

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const body = Object.fromEntries(Object.entries(draft).map(([key, value]) => [key, value.trim() || null]));
      const result = await addLead(body as LeadIn); // the attribution keys ride along; the generated type lists them once the API client is regenerated
      if (result.existing) {
        toast.info("That person is already in the inbox", { description: "Opening their lead instead of adding a second." });
        onExisting({ email: draft.email.trim(), status: result.status });
      } else {
        toast.success("Added to the inbox", { description: "It waits there as pending, like any other lead." });
        onDone();
      }
    } catch (problem) {
      setError(isApiError(problem) ? problem.message : "That didn't save. Try again.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title="Add a lead"
      description="One lead, typed in. It waits in the inbox as pending, with its source shown as Added by hand; nothing is added to the CRM until someone accepts it."
      className="w-[min(40rem,calc(100vw-2rem))]"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={busy || !ready} onClick={() => void submit()}>
            {busy ? "Adding…" : "Add lead"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        {error ? <p className="rounded-md bg-danger-soft px-3 py-2 text-sm text-danger">{error}</p> : null}
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Email (needed)">
            <Input type="email" value={draft.email} onChange={set("email")} autoFocus />
          </Field>
          <Field label="LinkedIn URL">
            <Input value={draft.linkedin_url} onChange={set("linkedin_url")} placeholder="linkedin.com/in/…" />
          </Field>
          <Field label="Type of lead" hint="Picks the marketing sequence. A partnership lead goes to the Partnerships side.">
            <Select value={draft.lead_type} onChange={set("lead_type")}>
              {LEAD_TYPES.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Asset" hint="The ebook, report or form it came from.">
            <Input value={draft.asset} onChange={set("asset")} />
          </Field>
          <Field label="First name" hint="Optional.">
            <Input value={draft.first_name} onChange={set("first_name")} />
          </Field>
          <Field label="Last name">
            <Input value={draft.last_name} onChange={set("last_name")} />
          </Field>
          <Field label="Company">
            <Input value={draft.company} onChange={set("company")} />
          </Field>
          <Field label="Website">
            <Input value={draft.website} onChange={set("website")} />
          </Field>
          <Field label="Title">
            <Input value={draft.title} onChange={set("title")} />
          </Field>
          <Field label="Phone">
            <Input value={draft.phone} onChange={set("phone")} />
          </Field>
          <Field label="Country">
            <Input value={draft.country} onChange={set("country")} />
          </Field>
        </div>
        <Field label="Notes">
          <Textarea value={draft.message} onChange={set("message")} rows={3} />
        </Field>
        <details open className="rounded-md border border-line-subtle px-3 py-2">
          <summary className="cursor-pointer text-sm font-medium text-fg">Attribution (optional)</summary>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            {ATTRIBUTION_FIELDS.filter((key) => key !== "asset").map((key) => (
              <Field key={key} label={ATTRIBUTION_LABELS[key]} className={key === "landing_page_url" ? "sm:col-span-2" : undefined}>
                <Input value={draft[key]} onChange={set(key)} />
              </Field>
            ))}
          </div>
        </details>
      </div>
    </Dialog>
  );
}
