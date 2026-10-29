import { useState } from "react";

import type { CompanyCard } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { createProspect } from "@/shared/api/legacyProspects";
import { Button, Field, Input, toast } from "@/shared/ui";
import type { PageContext } from "../messages";

/** "Jane Doe, MBA" as first and last name; the rep corrects either before saving. */
function split(name: string | undefined): [string, string] {
  const words = (name ?? "").split(",")[0].replace(/\(.*?\)/g, " ").split(/\s+/).filter(Boolean);
  return [words[0] ?? "", words.slice(1).join(" ")];
}

interface Props {
  context: PageContext;
  company: CompanyCard;
  onAdded: () => void;
}

/** Add the person on this profile to their account, with their LinkedIn profile saved on them. */
export function AddProspect({ context, company, onAdded }: Props) {
  const [first, last] = split(context.name);
  const [draft, setDraft] = useState({ first, last, title: context.headline ?? "", email: "" });
  const [saving, setSaving] = useState(false);
  const ready = draft.first.trim() && draft.last.trim();

  const save = async () => {
    setSaving(true);
    try {
      await createProspect({
        first_name: draft.first.trim(),
        last_name: draft.last.trim(),
        title: draft.title.trim() || null,
        email: draft.email.trim() || null,
        linkedin_url: context.url,
        company_id: company.account.id,
      });
      toast.success(`${draft.first.trim()} added to ${company.account.name}`);
      onAdded();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "They weren't added. Try again.");
    } finally {
      setSaving(false);
    }
  };

  return (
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
      <Field label="Email" hint="Optional. Leave it for Find people in the CRM if you don't have it.">
        <Input type="email" value={draft.email} onChange={(e) => setDraft({ ...draft, email: e.target.value })} placeholder="name@company.com" />
      </Field>
      <div className="flex justify-end">
        <Button type="submit" size="sm" variant="primary" disabled={!ready} loading={saving}>
          {`Add to ${company.account.name}`}
        </Button>
      </div>
    </form>
  );
}
