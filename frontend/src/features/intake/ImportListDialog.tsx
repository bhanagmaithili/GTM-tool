import { useState } from "react";

import { importLeads, useGetLeadSources } from "@/shared/api/generated/intake/intake";
import type { ImportRequest } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { secondChoices, secondKind } from "@/shared/lib/channels";
import { parseCsv } from "@/shared/lib/csv";
import { Button, Dialog, Field, Input, Select, toast } from "@/shared/ui";
import { ATTRIBUTION_LABELS, filledAttribution, type Attribution } from "./attribution";
import { ATTRIBUTION_FIELDS, LEAD_FIELDS, isAttributionField, suggestMapping, toLeads, type LeadField } from "./mapping";

const MAX_ROWS = 2000;

interface Sheet {
  file: string;
  headers: string[];
  rows: string[][];
  mapping: (LeadField | null)[];
}

/** An event or webinar list, in any layout: each column mapped to a lead field, then into the inbox under the event's name. */
export function ImportListDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const sources = useGetLeadSources({ query: { staleTime: 5 * 60_000 } });
  const [sheet, setSheet] = useState<Sheet | null>(null);
  const [name, setName] = useState("");
  const [channel, setChannel] = useState("");
  const [item, setItem] = useState("");
  const [defaults, setDefaults] = useState<Attribution>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const read = async (file: File | undefined) => {
    if (!file) return;
    const [headers = [], ...rows] = parseCsv(await file.text());
    if (!headers.length || !rows.length) return setError("That file has no rows under its header.");
    if (rows.length > MAX_ROWS) return setError(`That's ${rows.length} rows; import up to ${MAX_ROWS} at a time.`);
    setError(null);
    setSheet({ file: file.name, headers, rows, mapping: suggestMapping(headers) });
    setName((current) => current || file.name.replace(/\.(csv|tsv|txt)$/i, "").replace(/[_-]+/g, " "));
  };

  const leads = sheet ? toLeads(sheet.rows, sheet.headers, sheet.mapping) : [];
  const mapped = sheet?.mapping.some((field) => field === "email" || field === "name" || field === "first_name") ?? false;
  const mappedAttribution = (sheet?.mapping ?? []).filter(isAttributionField).map((key) => ATTRIBUTION_LABELS[key]);
  const plain = (sources.data ?? []).filter((option) => !option.flags?.needs_detail && !option.flags?.needs_event);
  // A channel with options files the list under one of them, as marketing leads need.
  const filed = plain.find((option) => option.value === channel);
  const pickItem = secondKind(filed) === "option";

  const submit = async () => {
    setBusy(true);
    try {
      // `attribution` (list-level defaults) is not in the generated request type until the client is regenerated.
      const request: ImportRequest & { attribution?: Attribution } = { form: name.trim(), channel: channel ? (pickItem ? `${channel}:${item}` : channel) : null, rows: leads };
      const applied = filledAttribution(defaults);
      if (applied) request.attribution = applied;
      const result = await importLeads(request);
      const skipped = result.errors?.length ?? 0;
      toast.success(`${result.pending} added to the inbox`, {
        description:
          [result.duplicates && `${result.duplicates} already there`, result.tests && `${result.tests} tests`, skipped && `${skipped} skipped`].filter(Boolean).join(", ") ||
          undefined,
      });
      onDone();
    } catch (problem) {
      setError(isApiError(problem) ? problem.message : "The import didn't go through. Try again.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title="Import an event or webinar list"
      description="Any CSV from the event tool or a spreadsheet. The leads wait in the inbox; nothing is added to the CRM until someone accepts them."
      className="w-[min(40rem,calc(100vw-2rem))]"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={busy || !sheet || !mapped || !name.trim() || (pickItem && !item)} onClick={() => void submit()}>
            {busy ? "Importing…" : leads.length ? `Import ${leads.length} leads` : "Import"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        {error ? <p className="rounded-md bg-danger-soft px-3 py-2 text-sm text-danger">{error}</p> : null}
        <Field label="The list" hint={sheet ? `${sheet.file}: ${sheet.rows.length} rows` : "A .csv file; semicolon and tab files work too."}>
          <Input type="file" accept=".csv,.tsv,.txt,text/csv" onChange={(event) => void read(event.target.files?.[0])} />
        </Field>
        {sheet ? (
          <>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Event or list name">
                <Input value={name} onChange={(event) => setName(event.target.value)} placeholder="HR Tech Summit 2026" />
              </Field>
              <Field label="Filed under">
                <Select value={channel} onChange={(event) => (setChannel(event.target.value), setItem(""))}>
                  <option value="">Events · {name.trim() || "this list"}</option>
                  {plain.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </Select>
              </Field>
              {pickItem ? (
                <Field label={`${filed?.label ?? "Channel"} option`} className="sm:col-start-2">
                  <Select value={item} onChange={(event) => setItem(event.target.value)}>
                    <option value="">Pick the option</option>
                    {secondChoices(filed, [], "").map((choice) => (
                      <option key={choice} value={choice}>
                        {choice}
                      </option>
                    ))}
                  </Select>
                </Field>
              ) : null}
            </div>
            <div className="flex flex-col gap-1.5">
              <p className="text-sm font-medium text-fg">Columns</p>
              <div className="grid max-h-64 gap-1.5 overflow-y-auto pr-1 sm:grid-cols-2">
                {sheet.headers.map((header, index) => (
                  <label key={`${header}-${index}`} className="flex items-center justify-between gap-2 rounded-md border border-line-subtle px-2 py-1 text-sm">
                    <span className="min-w-0 truncate text-fg" title={sheet.rows[0]?.[index]}>
                      {header}
                    </span>
                    <Select
                      value={sheet.mapping[index] ?? ""}
                      aria-label={`What ${header} holds`}
                      className="w-36 shrink-0"
                      onChange={(event) =>
                        setSheet({ ...sheet, mapping: sheet.mapping.map((field, i) => (i === index ? ((event.target.value || null) as LeadField | null) : field)) })
                      }
                    >
                      <option value="">Keep as is</option>
                      {LEAD_FIELDS.map((field) => (
                        <option key={field.key} value={field.key}>
                          {field.label}
                        </option>
                      ))}
                    </Select>
                  </label>
                ))}
              </div>
              {!mapped ? <p className="text-xs text-danger">Map at least an Email or a Name column.</p> : null}
              {mappedAttribution.length ? (
                <p className="text-xs text-fg-muted">Attribution read from the list: {mappedAttribution.join(", ")}.</p>
              ) : null}
            </div>
            <details className="rounded-md border border-line-subtle px-3 py-2">
              <summary className="cursor-pointer text-sm font-medium text-fg">Apply to every row (optional)</summary>
              <p className="mt-2 text-xs text-fg-muted">Used for rows that have no value of their own in the list.</p>
              <div className="mt-2 grid gap-3 sm:grid-cols-2">
                {ATTRIBUTION_FIELDS.map((key) => (
                  <Field key={key} label={ATTRIBUTION_LABELS[key]} className={key === "landing_page_url" ? "sm:col-span-2" : undefined}>
                    <Input value={defaults[key] ?? ""} onChange={(event) => setDefaults((current) => ({ ...current, [key]: event.target.value }))} />
                  </Field>
                ))}
              </div>
            </details>
          </>
        ) : null}
      </div>
    </Dialog>
  );
}
