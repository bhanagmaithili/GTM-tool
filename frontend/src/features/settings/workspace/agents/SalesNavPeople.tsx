import { useRef, useState } from "react";

import type { SalesNavOverview, SalesNavPersonView } from "@/shared/api/generated/model";
import { saveSalesnavPerson, uploadSalesnavCalibration, useGetSalesnavCalibration } from "@/shared/api/generated/watchtower/watchtower";
import { isApiError } from "@/shared/api/http";
import { formatRelative } from "@/shared/lib/format";
import { Button, Dialog, ErrorState, Input, Skeleton, Switch, Tooltip, toast } from "@/shared/ui";

function CalibrationDialog({ person, onClose }: { person: SalesNavPersonView | null; onClose: () => void }) {
  const query = useGetSalesnavCalibration(person?.user.id ?? "", { query: { enabled: Boolean(person) } });
  return (
    <Dialog open={person !== null} onOpenChange={(open) => !open && onClose()} side="right" title={person ? `${person.user.name}'s calibration` : "Calibration"} description={query.data?.received_at ? `Received ${formatRelative(query.data.received_at)}` : undefined}>
      {query.isLoading ? <Skeleton className="h-64" /> : null}
      {query.error ? <ErrorState title="The calibration didn't load" /> : null}
      {query.data ? <pre className="overflow-x-auto rounded-md bg-surface-overlay p-3 text-xs break-words whitespace-pre-wrap text-fg">{JSON.stringify(query.data.payload, null, 2)}</pre> : null}
    </Dialog>
  );
}

/** A calibration someone saved from their extension, for when it couldn't reach the CRM by itself. */
function UploadCalibration({ person, disabled, onSaved, label }: { person: SalesNavPersonView; disabled: boolean; onSaved: (next: SalesNavOverview) => void; label: string }) {
  const input = useRef<HTMLInputElement>(null);
  const read = async (file: File | undefined) => {
    if (!file) return;
    try {
      onSaved(await uploadSalesnavCalibration(person.user.id, { payload: JSON.parse(await file.text()) as Record<string, unknown> }));
      toast.success("Calibration added", { description: `It's on file for ${person.user.name}.` });
    } catch (error) {
      toast.error(error instanceof SyntaxError ? "That file isn't a calibration. It should be the .json the extension saved." : isApiError(error) ? error.message : "Couldn't add it");
    }
  };
  return (
    <>
      <input ref={input} type="file" accept=".json,application/json" aria-label={`Calibration file for ${person.user.name}`} className="sr-only" onChange={(event) => {
        void read(event.target.files?.[0]);
        event.target.value = "";
      }} />
      <Button size="sm" variant="ghost" disabled={disabled} onClick={() => input.current?.click()}>
        {label}
      </Button>
    </>
  );
}

/** Each AE's switches and how their extension is doing. An admin can turn saves on with or without a calibration on file. */
export function SalesNavPeople({ view, onSaved }: { view: SalesNavOverview; onSaved: (next: SalesNavOverview) => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [calibration, setCalibration] = useState<SalesNavPersonView | null>(null);
  const change = async (person: SalesNavPersonView, body: { enabled?: boolean; saves_enabled?: boolean; save_cap?: number | null }) => {
    setBusy(person.user.id);
    try {
      onSaved(await saveSalesnavPerson(person.user.id, body));
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't change that");
    } finally {
      setBusy(null);
    }
  };
  return (
    <div className="min-w-0 overflow-x-auto">
      <table className="w-full min-w-[46rem] text-left text-sm">
        <thead className="text-xs text-fg-muted">
          <tr>
            {["AE", "On", "Saves", "Saves a day", "Last sync", "Last sync read", "Stored", "Saved today", "Errors today", "Waiting", "Calibration"].map((label) => (
              <th key={label} scope="col" className="px-4 py-2 font-normal whitespace-nowrap first:pl-4">
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line-subtle">
          {view.people.map((person) => {
            const off = !view.can_edit || busy === person.user.id;
            return (
              <tr key={person.user.id}>
                <td className="px-4 py-2 whitespace-nowrap">
                  <span className="font-medium text-fg">{person.user.name}</span>
                  {/* Sync waits for their Watchtower to see a Sales Navigator page (spec 48.7). */}
                  {person.salesnav_seen_at ? null : <span className="block text-xs text-fg-muted">Waiting for Sales Navigator</span>}
                </td>
                <td className="px-4 py-2">
                  <Switch checked={person.enabled} disabled={off} label={`Extension for ${person.user.name}`} onChange={(enabled) => void change(person, { enabled })} />
                </td>
                <td className="px-4 py-2">
                  <Tooltip content={person.calibration_at ? "Saves leads on Sales Navigator for them." : "No calibration on file yet. You can still turn saves on, and it goes in the access log."}>
                    <span>
                      <Switch checked={person.saves_enabled} disabled={off} label={`Saves for ${person.user.name}`} onChange={(saves_enabled) => void change(person, { saves_enabled })} />
                    </span>
                  </Tooltip>
                </td>
                <td className="px-4 py-2">
                  <Input
                    key={person.save_cap ?? "default"}
                    type="number"
                    min={1}
                    max={100}
                    aria-label={`Saves a day for ${person.user.name}`}
                    placeholder={String(view.settings.save_cap)}
                    defaultValue={person.save_cap ?? ""}
                    disabled={off}
                    onBlur={(event) => {
                      const typed = event.target.value.trim();
                      const next = typed ? Number(typed) : null;
                      if (next !== (person.save_cap ?? null)) void change(person, { save_cap: next });
                    }}
                    className="h-8 w-20"
                  />
                </td>
                <td className="px-4 py-2 whitespace-nowrap text-fg-muted">{person.last_sync_at ? formatRelative(person.last_sync_at) : "Never"}</td>
                <td className="px-4 py-2 tabular-nums">{person.alerts_read}</td>
                <td className="px-4 py-2 tabular-nums">{person.signals_stored}</td>
                <td className="px-4 py-2 tabular-nums">{person.saves_today}</td>
                <td className="px-4 py-2 tabular-nums">
                  {person.errors_today ? (
                    <Tooltip content={person.last_error ?? "Failed"}>
                      <span className="text-danger">{person.errors_today}</span>
                    </Tooltip>
                  ) : (
                    0
                  )}
                </td>
                <td className="px-4 py-2 tabular-nums">{person.pending}</td>
                <td className="px-4 py-2 whitespace-nowrap">
                  {person.calibration_at ? (
                    <Button size="sm" variant="ghost" onClick={() => setCalibration(person)}>
                      Review
                    </Button>
                  ) : (
                    <span className="text-fg-subtle">None yet</span>
                  )}
                  {view.can_edit ? <UploadCalibration person={person} disabled={off} onSaved={onSaved} label={person.calibration_at ? "Replace" : "Upload"} /> : null}
                </td>
              </tr>
            );
          })}
          {view.people.length === 0 ? (
            <tr>
              <td colSpan={10} className="px-4 py-3 text-fg-muted">
                No AEs yet.
              </td>
            </tr>
          ) : null}
        </tbody>
      </table>
      <CalibrationDialog person={calibration} onClose={() => setCalibration(null)} />
    </div>
  );
}
