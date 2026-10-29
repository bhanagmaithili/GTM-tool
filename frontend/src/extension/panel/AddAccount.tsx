import { useState } from "react";

import type { AccountListItem } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Field, Input, KeyValue, toast } from "@/shared/ui";
import type { PageContext } from "../messages";
import { Fields, Panel } from "./Cards";
import { addAccountWithDetails, detailsFromPage, domainOf, fillFromLinkedIn, missingDetails, type CompanyDetails } from "./companyDetails";
import { openInTab } from "./tabs";

/** What LinkedIn shows about the company, beyond its name and website. */
function Captured({ details }: { details: CompanyDetails }) {
  const rows = [
    ["Industry", details.industry],
    ["Employees", details.employeeCount?.toLocaleString("en-US")],
    ["Headquarters", details.headquarters],
  ].filter((row): row is [string, string] => Boolean(row[1]));
  if (!rows.length && !details.description) return null;
  return (
    <div className="flex flex-col gap-1.5 rounded-md bg-surface-raised px-3 py-2">
      <p className="text-xs font-medium text-fg-muted">From LinkedIn</p>
      <Fields>
        {rows.map(([label, value]) => (
          <KeyValue key={label} label={label}>
            {value}
          </KeyValue>
        ))}
      </Fields>
      {details.description ? <p className="line-clamp-3 text-xs text-fg-muted">{details.description}</p> : null}
    </div>
  );
}

interface AddProps {
  context: PageContext;
  tabId: number | null;
  onAdded: () => void;
}

/** Not in the CRM: add the company as an account with what its LinkedIn page shows; the CRM researches the rest. */
export function AddAccount({ context, tabId, onAdded }: AddProps) {
  // A company page brings its About tab's details; a website brings its own domain.
  const captured: CompanyDetails =
    context.kind === "company" ? detailsFromPage(context) : { name: context.company ?? "", domain: context.kind === "other" ? domainOf(context.url) : undefined };
  const [draft, setDraft] = useState({ name: captured.name, domain: captured.domain ?? "" });
  const [saving, setSaving] = useState(false);
  // On the company's main page the About tab isn't loaded; it has the website, industry and size.
  const aboutUrl = context.kind === "company" && context.companyUrl && !captured.industry && !captured.domain ? `${context.companyUrl}about/` : null;
  const add = async () => {
    setSaving(true);
    try {
      await addAccountWithDetails({ ...captured, name: draft.name.trim(), domain: draft.domain.trim() || undefined });
      toast.success(`${draft.name.trim()} added. The CRM is researching the rest.`);
      onAdded();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : error instanceof Error ? error.message : "It wasn't added. Try again.");
    } finally {
      setSaving(false);
    }
  };
  return (
    <Panel title="Add the account">
      <Field label="Company">
        <Input value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
      </Field>
      <Field label="Website" hint="New accounts are researched like an import, which uses data credits.">
        <Input value={draft.domain} onChange={(e) => setDraft({ ...draft, domain: e.target.value })} placeholder="acme.com" />
      </Field>
      <Captured details={captured} />
      {aboutUrl ? (
        <button type="button" onClick={() => openInTab(tabId, aboutUrl)} className="self-start text-sm text-accent hover:underline">
          Open the About tab to bring in its website, industry and size
        </button>
      ) : null}
      <div className="flex justify-end">
        <Button size="sm" variant="primary" disabled={!draft.name.trim()} loading={saving} onClick={() => void add()}>
          Add account
        </Button>
      </div>
    </Panel>
  );
}

/** An account missing details its LinkedIn page has: fill in only the empty ones. */
export function FillIn({ account, context, onFilled }: { account: AccountListItem; context: PageContext; onFilled: () => void }) {
  const details = detailsFromPage(context);
  const missing = missingDetails(account, details);
  const [saving, setSaving] = useState(false);
  if (!missing.length) return null;
  const fill = async () => {
    setSaving(true);
    try {
      await fillFromLinkedIn(account, details);
      toast.success(`${missing.length === 1 ? "1 detail" : `${missing.length} details`} filled in on ${account.name}`);
      onFilled();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save. Try again.");
    } finally {
      setSaving(false);
    }
  };
  return (
    <Panel title="Missing in the CRM">
      <Fields>
        {missing.map((row) => (
          <KeyValue key={row.label} label={row.label}>
            {row.value}
          </KeyValue>
        ))}
      </Fields>
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs text-fg-muted">From its LinkedIn page. Nothing already set is replaced.</span>
        <Button size="sm" variant="primary" loading={saving} onClick={() => void fill()}>
          Fill in
        </Button>
      </div>
    </Panel>
  );
}
