import { ExternalLink } from "lucide-react";
import { useState } from "react";

import { isApiError } from "@/shared/api/http";
import { createProspect } from "@/shared/api/legacyProspects";
import { Button, Field, Input, toast } from "@/shared/ui";
import type { PageContext } from "../messages";
import { Panel } from "./Cards";
import { addAccountWithDetails, domainFromEmail } from "./companyDetails";
import { openInTab } from "./tabs";

/** "Jane Doe, MBA" as first and last name; the rep corrects either before saving. */
function split(name: string | undefined): [string, string] {
  const words = (name ?? "").split(",")[0].replace(/\(.*?\)/g, " ").split(/\s+/).filter(Boolean);
  return [words[0] ?? "", words.slice(1).join(" ")];
}

interface Props {
  context: PageContext;
  tabId: number | null;
  onAdded: () => void;
}

/** The person's company isn't in the CRM: add the account and the prospect in one go. A work email gives the website. */
export function AddPersonAndCompany({ context, tabId, onAdded }: Props) {
  const [first, last] = split(context.name);
  const [draft, setDraft] = useState({ first, last, title: context.headline ?? "", email: "", company: context.company ?? "", domain: "" });
  const [saving, setSaving] = useState(false);
  const domain = draft.domain.trim() || domainFromEmail(draft.email) || "";
  const ready = draft.first.trim() && draft.last.trim() && draft.company.trim();

  const save = async () => {
    setSaving(true);
    try {
      const companyId = await addAccountWithDetails({ name: draft.company.trim(), domain: domain || undefined });
      await createProspect({
        first_name: draft.first.trim(),
        last_name: draft.last.trim(),
        title: draft.title.trim() || null,
        email: draft.email.trim() || null,
        linkedin_url: context.url,
        company_id: companyId,
      });
      toast.success(`${draft.first.trim()} and ${draft.company.trim()} added. The CRM is researching the account.`);
      onAdded();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : error instanceof Error ? error.message : "They weren't added. Try again.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Panel title="Add them and their company">
      <form
        className="flex flex-col gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          if (ready) void save();
        }}
      >
        <div className="grid grid-cols-2 gap-2">
          <Field label="First name">
            <Input value={draft.first} onChange={(e) => setDraft({ ...draft, first: e.target.value })} />
          </Field>
          <Field label="Last name">
            <Input value={draft.last} onChange={(e) => setDraft({ ...draft, last: e.target.value })} />
          </Field>
        </div>
        <Field label="Title">
          <Input value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} />
        </Field>
        <Field label="Work email" hint="Optional. Its domain becomes the company's website.">
          <Input type="email" value={draft.email} onChange={(e) => setDraft({ ...draft, email: e.target.value })} placeholder="name@company.com" />
        </Field>
        <div className="grid grid-cols-2 gap-2">
          <Field label="Company">
            <Input value={draft.company} onChange={(e) => setDraft({ ...draft, company: e.target.value })} />
          </Field>
          <Field label="Website">
            <Input value={draft.domain} onChange={(e) => setDraft({ ...draft, domain: e.target.value })} placeholder={domain || "acme.com"} />
          </Field>
        </div>
        {context.companyUrl ? (
          <button type="button" onClick={() => openInTab(tabId, `${context.companyUrl}about/`)} className="inline-flex items-center gap-1 self-start text-sm text-accent hover:underline">
            {`Open ${draft.company || "the company"} on LinkedIn for its industry and size`} <ExternalLink aria-hidden className="size-3.5" />
          </button>
        ) : null}
        <div className="flex justify-end">
          <Button type="submit" size="sm" variant="primary" disabled={!ready} loading={saving}>
            {`Add ${draft.first.trim() || "them"} and ${draft.company.trim() || "the company"}`}
          </Button>
        </div>
      </form>
    </Panel>
  );
}
