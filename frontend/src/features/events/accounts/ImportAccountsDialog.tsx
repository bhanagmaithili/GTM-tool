import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import type { ImportIn, ImportPreview } from "@/shared/api/generated/model";
import { commitEventAccountImport, getListEventAccountsQueryKey, previewEventAccountImport } from "@/shared/api/generated/event-accounts/event-accounts";
import { isApiError } from "@/shared/api/http";
import { Badge, Button, Dialog, Field, Spinner, Switch, Textarea, toast } from "@/shared/ui";

import { matchLabel } from "./format";
import { ImportSplitView } from "./ImportSplitView";
import { GROUPS, GROUP_LABEL, GROUP_TONE } from "./labels";

/**
 * Import a company list onto an event. The preview saves nothing: it shows each company's match, its group and its owner. A similar name is only a suggestion;
 * a company that matches nothing stays as it came, and no account is ever created.
 */
export function ImportAccountsDialog({ eventId, open, onClose }: { eventId: string; open: boolean; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [csv, setCsv] = useState("");
  const [notAttending, setNotAttending] = useState(false);
  const [dnc, setDnc] = useState("");
  const [filename, setFilename] = useState<string | undefined>();
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [links, setLinks] = useState<Record<string, string | null>>({});
  const [busy, setBusy] = useState(false);
  const body = (): ImportIn => ({ csv, filename, not_attending: notAttending, links, do_not_contact_text: dnc.trim() || undefined });
  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    try {
      await work();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't work");
    } finally {
      setBusy(false);
    }
  };
  const reset = () => {
    setCsv("");
    setPreview(null);
    setLinks({});
    setFilename(undefined);
    onClose();
  };
  const readFile = async (file: File | undefined) => {
    if (!file) return;
    setFilename(file.name);
    setCsv(await file.text());
    setPreview(null);
  };
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !next && reset()}
      title="Import accounts"
      description="A company and a domain per line, from a spreadsheet or past attendees and sponsors. Nothing is saved until you send them, and they join the event's list only when an approver adds them."
      footer={
        <>
          <Button variant="ghost" onClick={reset}>
            Cancel
          </Button>
          <Button variant={preview ? "ghost" : "primary"} disabled={busy || !csv.trim()} onClick={() => run(async () => setPreview(await previewEventAccountImport(eventId, body())))} data-tour="event-import-preview">
            {busy ? "Checking…" : preview ? "Check again" : "Preview"}
          </Button>
          {preview ? (
            <Button
              variant="primary"
              disabled={busy || preview.will_add === 0}
              data-tour="event-import-commit"
              onClick={() =>
                run(async () => {
                  const done = await commitEventAccountImport(eventId, body());
                  await queryClient.invalidateQueries({ queryKey: getListEventAccountsQueryKey(eventId) });
                  toast.success(`${done.sent_to_review ?? done.added} accounts sent to an approver's review, ${done.already_there} already on the list`);
                  reset();
                })
              }
            >
              Send {preview.will_go_to_review ?? preview.will_add} to review
            </Button>
          ) : null}
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex h-8 cursor-pointer items-center rounded-md border border-line bg-surface px-3 text-sm font-medium text-fg shadow-card hover:bg-surface-hover focus-within:ring-3 focus-within:ring-ring-soft">
            <input type="file" accept=".csv,.tsv,.txt" aria-label="Choose a file" onChange={(event) => void readFile(event.target.files?.[0])} className="sr-only" />
            Choose a file
          </label>
          <span className="min-w-0 text-sm break-words text-fg-muted">{filename ?? "No file chosen"}</span>
        </div>
        <Field label="Or paste the list" hint="First row: Company, Domain (and optionally Role).">
          <Textarea rows={5} value={csv} placeholder={"Company,Domain\nAcme,acme.com"} onChange={(event) => { setCsv(event.target.value); setPreview(null); }} />
        </Field>
        <Field label="Do-not-contact list (optional)" hint="Domains or emails, one per line, or a file's text. It is applied first: a company on it is left out and shown in the preview.">
          <Textarea rows={3} value={dnc} onChange={(event) => { setDnc(event.target.value); setPreview(null); }} />
        </Field>
        <span className="flex items-center gap-2 text-sm text-fg">
          <Switch checked={notAttending} label="These should be there but aren't (past attendees)" onChange={(next) => { setNotAttending(next); setPreview(null); }} />
          These should be there but aren't (past attendees)
        </span>
        {busy && !preview ? <Spinner /> : null}
        {preview ? (
          <div className="flex flex-col gap-2" data-tour="event-import-result">
            <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-sm sm:grid-cols-3" data-tour="event-import-counts">
              {([
                ["Matched to an existing account", preview.matched],
                ["Not in the CRM yet", preview.unmatched],
                ["With a suggestion", preview.suggested],
                ["Already on this list", preview.already_on_event],
                ["Repeated", preview.repeats],
                ["Empty", preview.empty],
                ["Left out: do not contact", preview.excluded_do_not_contact],
                ["Would have no owner", preview.unowned],
              ] as [string, number | undefined][]).map(([label, value]) => (
                <div key={label} className="flex min-w-0 flex-col rounded-md bg-surface-overlay px-2 py-1">
                  <dt className="text-xs break-words text-fg-muted">{label}</dt>
                  <dd className="font-medium text-fg tabular-nums">{value ?? 0}</dd>
                </div>
              ))}
            </dl>
            <p className="text-xs text-fg-muted">No account is created.</p>
            {preview.split ? <ImportSplitView split={preview.split} /> : null}
            <div className="flex flex-wrap gap-1">
              {GROUPS.filter((group) => preview.by_group[group]).map((group) => (
                <Badge key={group} tone={GROUP_TONE[group]}>
                  {GROUP_LABEL[group]} {preview.by_group[group]}
                </Badge>
              ))}
            </div>
            <ul className="divide-y divide-line rounded-md border border-line text-sm">
              {preview.lines.map((line) => (
                <li key={line.row} className="flex flex-col gap-1 px-3 py-2">
                  <div className="flex min-w-0 items-baseline gap-2">
                    <span className="shrink-0 text-xs text-fg-subtle tabular-nums">{line.row}</span>
                    <span className="min-w-0 font-medium break-words text-fg">{line.account_name ?? (line.company || line.domain)}</span>
                  </div>
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1 pl-6 text-xs text-fg-muted">
                    {line.outcome === "suggest" && line.suggested_id ? (
                      <label className="flex items-start gap-1.5 break-words">
                        <input type="checkbox" className="mt-0.5" checked={links[String(line.row)] === line.suggested_id} onChange={(event) => { setLinks({ ...links, [String(line.row)]: event.target.checked ? line.suggested_id! : null }); setPreview(null); }} />
                        <span>{matchLabel("near")}: same as {line.suggested_name}</span>
                      </label>
                    ) : (
                      <span className="break-words">{line.note ?? (line.outcome === "match" ? matchLabel(line.match_kind) : "Not in the CRM")}</span>
                    )}
                    {line.group ? <Badge tone={GROUP_TONE[line.group]}>{GROUP_LABEL[line.group]}</Badge> : null}
                    <span className="break-words">{line.ae?.name ?? line.sdr?.name ?? "No owner"}</span>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </Dialog>
  );
}
