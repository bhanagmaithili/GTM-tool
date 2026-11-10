import { useQueryClient } from "@tanstack/react-query";
import { Library } from "lucide-react";
import { useState } from "react";

import {
  addSource, changeSource, getListSourcesQueryKey, getOverviewQueryKey, resetSource, setSendState, useListSources, useOverview,
} from "@/shared/api/generated/sourcing/sourcing";
import type { SourceRead } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatNumber, formatStoredTime } from "@/shared/lib/format";
import { Button, Field, Input, Select, Skeleton, Switch, toast } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

const MOTIONS = ["M1", "M2", "M3", "M4"];
const CHANNELS = ["g2_gartner", "lookalike", "tech_list", "marketplace", "hiring", "conference", "feed", "tracxn", "page_list", "yc"];

function stateNote(row: SourceRead): string {
  if (row.exhausted) return `Resting${row.exhausted_until ? ` until ${row.exhausted_until}` : ""}`;
  if (row.error_streak > 0) return `${row.last_status ?? "error"} ${row.error_streak} time${row.error_streak === 1 ? "" : "s"}: ${row.last_error ?? ""}`;
  return row.last_mined_at ? "Reading" : "Not read yet";
}

/** The sources the research runs read and where each has got to (admins). Studio never changes these: the CRM does, from each run's result. */
export function SourcingSourcesCard() {
  const queryClient = useQueryClient();
  const [motion, setMotion] = useState("");
  const [q, setQ] = useState("");
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [adding, setAdding] = useState({ source_id: "", channel: "page_list", motion: "M1", name: "", url_or_query: "" });
  const params = { ...(motion ? { motion } : {}), ...(q.trim() ? { q: q.trim() } : {}), limit: 50 };
  const list = useListSources(params);
  const overview = useOverview();
  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: getListSourcesQueryKey(params) });
    await queryClient.invalidateQueries({ queryKey: getOverviewQueryKey() });
  };
  const run = async (work: () => Promise<unknown>, done = "Saved") => {
    try {
      await work();
      toast.success(done);
      await refresh();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    }
  };
  const saveUrl = async (row: SourceRead) => {
    const url = (edits[row.source_id] ?? row.url_or_query).trim();
    if (url === row.url_or_query) return;
    const hasState = row.last_mined_at !== null || row.next_page > 1 || row.exhausted;
    if (hasState && !window.confirm("Changing the address starts this source again from page 1. Do that?")) return;
    await run(async () => {
      await changeSource(row.source_id, { url_or_query: url, confirm_reset: true });
      setEdits((current) => Object.fromEntries(Object.entries(current).filter(([key]) => key !== row.source_id)));
    });
  };
  if (list.isLoading || overview.isLoading) return <Skeleton className="h-48" />;
  const view = overview.data;
  const rows = list.data?.items ?? [];
  return (
    <SettingsCard
      tour="sourcing-sources"
      title="Sourcing sources"
      icon={<Library aria-hidden className="size-4 text-fg-muted" />}
      description="Every source the research reads, and where each has got to. The CRM moves these from each finished run; Studio only reads them. Nothing is sent to Studio until the switch below is on."
    >
      <div className="flex items-center justify-between gap-4 border-b border-line-subtle px-4 py-3">
        <div className="min-w-0 text-sm">
          <p className="text-fg">Send source state to Studio</p>
          <p className="text-xs text-fg-muted">
            {view ? view.sizes.map((size) => `${size.motion}: ${size.rows_sent} rows, ${formatNumber(size.bytes_sent)} bytes`).join(" · ") : ""} (at most {view?.limits.max_rows ?? 40} rows and {formatNumber(view?.limits.byte_budget ?? 0)} bytes a run)
          </p>
        </div>
        <Switch label="Send source state to Studio" checked={view?.send_state ?? false} onChange={(on) => void run(() => setSendState({ on }))} />
      </div>
      <div className="grid grid-cols-1 gap-3 px-4 py-3 md:grid-cols-4">
        <Field label="Motion">
          <Select aria-label="Motion" value={motion} onChange={(event) => setMotion(event.target.value)}>
            <option value="">All</option>
            {MOTIONS.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Search">
          <Input aria-label="Search sources" value={q} onChange={(event) => setQ(event.target.value)} />
        </Field>
      </div>
      {rows.length === 0 ? (
        <p className="px-4 pb-3 text-sm text-fg-muted">No sources yet. They are added by hand below, or loaded from an approved list.</p>
      ) : (
        <div className="overflow-x-auto px-4 pb-3">
          <table className="w-full text-left text-sm">
            <thead className="text-xs text-fg-muted">
              <tr>
                {["On", "Source", "Address or query", "Next page", "Last read", "New / seen", "State", ""].map((label) => (
                  <th key={label} className="py-1 pr-3 font-medium">
                    {label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.source_id} className="border-t border-line-subtle align-top">
                  <td className="py-1.5 pr-3">
                    <Switch label={`${row.source_id} on`} checked={row.enabled} onChange={(on) => void run(() => changeSource(row.source_id, { enabled: on }))} />
                  </td>
                  <td className="py-1.5 pr-3">
                    <div className="text-fg">{row.name || row.source_id}</div>
                    <div className="text-xs text-fg-muted">
                      {row.source_id} · {row.motion} · {row.channel}
                    </div>
                  </td>
                  <td className="py-1.5 pr-3">
                    <Input aria-label={`${row.source_id} address`} value={edits[row.source_id] ?? row.url_or_query} onChange={(event) => setEdits((current) => ({ ...current, [row.source_id]: event.target.value }))} onBlur={() => void saveUrl(row)} />
                  </td>
                  <td className="py-1.5 pr-3 tabular-nums">
                    {row.next_page}
                    {row.total_pages ? ` of ${row.total_pages}` : ""}
                  </td>
                  <td className="py-1.5 pr-3">{row.last_mined_at ? formatStoredTime(row.last_mined_at) : "Never"}</td>
                  <td className="py-1.5 pr-3 tabular-nums">
                    {row.last_new_count} / {row.last_seen_count}
                    {row.empty_streak > 0 ? ` (${row.empty_streak} empty)` : ""}
                  </td>
                  <td className="py-1.5 pr-3 text-xs">{stateNote(row)}</td>
                  <td className="py-1.5">
                    <Button size="sm" variant="secondary" onClick={() => void run(() => resetSource(row.source_id), "Back to page 1")}>
                      Reset
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-2 text-xs text-fg-muted">{list.data?.total ?? 0} sources.</p>
        </div>
      )}
      <div className="grid grid-cols-1 gap-3 border-t border-line-subtle px-4 py-3 md:grid-cols-3">
        <Field label="New source id (lower case, no spaces)">
          <Input aria-label="New source id" value={adding.source_id} onChange={(event) => setAdding((current) => ({ ...current, source_id: event.target.value }))} />
        </Field>
        <Field label="Name">
          <Input aria-label="New source name" value={adding.name} onChange={(event) => setAdding((current) => ({ ...current, name: event.target.value }))} />
        </Field>
        <Field label="Address or query">
          <Input aria-label="New source address" value={adding.url_or_query} onChange={(event) => setAdding((current) => ({ ...current, url_or_query: event.target.value }))} />
        </Field>
        <Field label="Channel">
          <Select aria-label="New source channel" value={adding.channel} onChange={(event) => setAdding((current) => ({ ...current, channel: event.target.value }))}>
            {CHANNELS.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Motion">
          <Select aria-label="New source motion" value={adding.motion} onChange={(event) => setAdding((current) => ({ ...current, motion: event.target.value }))}>
            {MOTIONS.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </Select>
        </Field>
        <div className="flex items-end">
          <Button
            disabled={!adding.source_id.trim() || !adding.url_or_query.trim()}
            onClick={() => void run(async () => { await addSource({ ...adding, source_id: adding.source_id.trim(), enabled: false }); setAdding({ ...adding, source_id: "", name: "", url_or_query: "" }); }, "Added, switched off")}
          >
            Add a source
          </Button>
        </div>
      </div>
    </SettingsCard>
  );
}
