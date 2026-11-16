import { useQueryClient } from "@tanstack/react-query";
import { Download, Newspaper, Plus, Upload } from "lucide-react";
import { useState } from "react";

import type { PressTarget } from "@/shared/api/generated/model";
import { getListPressTargetsQueryKey, useArchivePressTarget, useListPressTargets, useRestorePressTarget } from "@/shared/api/generated/press-targets/press-targets";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { apiBlob, isApiError } from "@/shared/api/http";
import { formatDate } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, SearchInput, Select, Skeleton, Tag, toast } from "@/shared/ui";
import { HistoryDialog } from "./HistoryDialog";
import { ImportDialog } from "./ImportDialog";
import { MentionsCard } from "./MentionsCard";
import { TargetDialog } from "./TargetDialog";
import { kindLabel, KINDS, STATUSES, statusInfo } from "./targets";

/** The analyst and press list: who we pitch, at which outlet, where it stands. Filters, search, CSV export and import. Nothing is sent or drafted from here. */
export function PressTargetsPage() {
  const queryClient = useQueryClient();
  const me = useMe().data;
  const team = useListTeamMembers({ query: { staleTime: 300_000 } }).data;
  const [status, setStatus] = useState("");
  const [owner, setOwner] = useState("");
  const [kind, setKind] = useState("");
  const [outlet, setOutlet] = useState("");
  const [search, setSearch] = useState("");
  const [archived, setArchived] = useState(false);
  const [editing, setEditing] = useState<PressTarget | "new" | null>(null);
  const [history, setHistory] = useState<PressTarget | null>(null);
  const [importing, setImporting] = useState(false);
  const params = {
    ...(status ? { status: status as never } : {}), ...(owner ? { owner_id: owner } : {}), ...(kind ? { kind: kind as never } : {}),
    ...(outlet.trim() ? { outlet: outlet.trim() } : {}), ...(search.trim() ? { q: search.trim() } : {}), ...(archived ? { include_archived: true } : {}),
  };
  const targets = useListPressTargets(params, { query: { staleTime: 30_000 } });
  const archive = useArchivePressTarget();
  const restore = useRestorePressTarget();
  const refresh = () => void queryClient.invalidateQueries({ queryKey: getListPressTargetsQueryKey() });
  const filtered = Boolean(status || owner || kind || outlet.trim() || search.trim());

  const run = async (action: () => Promise<unknown>, done: string) => {
    try {
      await action();
      toast.success(done);
      refresh();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That wasn't saved");
    }
  };
  const exportCsv = async () => {
    try {
      const { include_archived: _skip, ...rest } = params as Record<string, unknown>;
      const url = URL.createObjectURL(await apiBlob(`/api/v2/press-targets/export?${new URLSearchParams(rest as Record<string, string>).toString()}`));
      Object.assign(document.createElement("a"), { href: url, download: "press-targets.csv" }).click();
      URL.revokeObjectURL(url);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "The export didn't download");
    }
  };

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Newspaper />
          </IconMark>
        }
        title="Press targets"
        description="Analysts, journalists and podcast hosts we pitch: where each one stands and who owns it. The CRM sends and drafts nothing."
        actions={
          <span className="flex flex-wrap gap-2">
            <Button size="sm" onClick={() => setImporting(true)}>
              <Upload /> Import CSV
            </Button>
            <Button size="sm" onClick={() => void exportCsv()}>
              <Download /> Export CSV
            </Button>
            <Button size="sm" variant="primary" onClick={() => setEditing("new")}>
              <Plus /> Add a target
            </Button>
          </span>
        }
      />
      <div className="flex flex-col gap-4 px-4 py-5 md:px-6">
        <MentionsCard />
        <div className="flex flex-wrap items-end gap-2">
          <SearchInput value={search} onChange={setSearch} placeholder="Search name, outlet, notes" aria-label="Search targets" className="w-full sm:w-64" />
          <Select aria-label="Status" value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="">Any status</option>
            {STATUSES.map((item) => (
              <option key={item.value} value={item.value}>
                {item.label}
              </option>
            ))}
          </Select>
          <Select aria-label="Owner" value={owner} onChange={(event) => setOwner(event.target.value)}>
            <option value="">Any owner</option>
            {team?.map((person) => (
              <option key={person.id} value={person.id}>
                {person.id === me?.id ? `${person.name} (you)` : person.name}
              </option>
            ))}
          </Select>
          <Select aria-label="Kind" value={kind} onChange={(event) => setKind(event.target.value)}>
            <option value="">Any kind</option>
            {KINDS.map((item) => (
              <option key={item.value} value={item.value}>
                {item.label}
              </option>
            ))}
          </Select>
          <SearchInput value={outlet} onChange={setOutlet} placeholder="Outlet" aria-label="Outlet" className="w-full sm:w-40" />
          <label className="flex items-center gap-1.5 text-sm text-fg-muted">
            <input type="checkbox" checked={archived} onChange={(event) => setArchived(event.target.checked)} /> Show archived
          </label>
        </div>
        {targets.isLoading ? (
          <Skeleton className="h-48" />
        ) : targets.error || !targets.data ? (
          <ErrorState title="Couldn't load the targets" />
        ) : targets.data.length === 0 ? (
          <EmptyState title={filtered ? "No targets match" : "Nothing here yet"} description={filtered ? "Clear a filter to see more." : "Add a target, or import an existing list from a CSV."} />
        ) : (
          <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-border bg-surface">
            {targets.data.map((target) => {
              const info = statusInfo(target.status);
              return (
                <li key={target.id} className="flex flex-col gap-1.5 px-4 py-3">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="font-medium break-words">{target.name}</span>
                    <span className="text-fg-muted">at {target.outlet}</span>
                    <Tag color="gray">{kindLabel(target.kind)}</Tag>
                    <Tag color={info.color}>{info.label}</Tag>
                    {target.archived ? <Tag color="gray">Archived</Tag> : null}
                  </span>
                  <span className="text-sm text-fg-muted">
                    {target.owner ? `${target.owner.name} owns it` : "No owner"} ·{" "}
                    {target.last_contact_on
                      ? `Last contact ${formatDate(target.last_contact_on)}${target.last_contact_set_by ? `, set by ${target.last_contact_set_by.name}` : ""}`
                      : "No contact yet"}
                  </span>
                  {target.pitch_piece ? (
                    <a href="/marketing/review-send" className="self-start text-sm text-accent underline">
                      Pitch: {target.pitch_piece.title} ({target.pitch_piece.status})
                    </a>
                  ) : null}
                  {target.notes ? <span className="rounded-md bg-surface-raised px-3 py-2 text-sm whitespace-pre-wrap break-words">{target.notes}</span> : null}
                  <span className="flex flex-wrap gap-2">
                    {target.archived ? (
                      <Button size="sm" disabled={restore.isPending} onClick={() => void run(() => restore.mutateAsync({ targetId: target.id }), "Put back")}>
                        Restore
                      </Button>
                    ) : (
                      <>
                        <Button size="sm" onClick={() => setEditing(target)}>
                          Change
                        </Button>
                        <Button size="sm" disabled={archive.isPending} onClick={() => void run(() => archive.mutateAsync({ targetId: target.id }), "Taken off the list")}>
                          Archive
                        </Button>
                      </>
                    )}
                    <Button size="sm" variant="ghost" onClick={() => setHistory(target)}>
                      History
                    </Button>
                  </span>
                </li>
              );
            })}
          </ul>
        )}
      </div>
      {editing ? <TargetDialog target={editing === "new" ? undefined : editing} team={team} meId={me?.id} onClose={() => setEditing(null)} /> : null}
      {history ? <HistoryDialog targetId={history.id} name={history.name} onClose={() => setHistory(null)} /> : null}
      {importing ? <ImportDialog onClose={() => setImporting(false)} /> : null}
    </Page>
  );
}

export default PressTargetsPage;
