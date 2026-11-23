import { Plus, Settings2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { formatDateTime } from "@/shared/lib/format";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { useMe } from "@/shared/session/me";
import { Button, EmptyState, ErrorState, Page, PageHeader, SearchInput, Select, Skeleton, Tag } from "@/shared/ui";
import { ApprovalSettingsDialog } from "../review/ApprovalSettingsDialog";
import { NewPieceDialog } from "../review/NewPieceDialog";
import { kindLabel, STATUS } from "../review/pieces";
import type { PieceStatus } from "../piecepage/piecesListApi";
import { TABS, rowTarget, tabOf, useTabCounts, useTabPieces } from "./piecesTabs";

const EMPTY = { review: "Nothing is waiting on you.", pending: "Nothing is with another reviewer.", ready: "", published: "Nothing has been published yet.", all: "No pieces yet. Pieces appear here when a channel on the new flow starts one." } as const;
const STATES: PieceStatus[] = ["draft", "in_review", "sent_back", "approved", "posted"];

/** Review and publish: ONE page, five tabs. To review (the default) is everything that waits on ME; Pending approval is what is with someone else; Ready to publish is the Publish page's list (approved pieces by destination) moved in as a tab body, a row opening the piece page, where the Publish card is; Published is what was posted; All is every piece of the channels on the new flow. A row opens where its next step happens: the piece page, or the Ready to publish tab for an approved piece. Nothing is posted or sent from here. */
export default function PiecesPage() {
  const [params, setParams] = useSearchParams();
  const tab = tabOf(params.get("tab"));
  const counts = useTabCounts();
  const [status, setStatus] = useState<PieceStatus | "">("");
  const [channel, setChannel] = useState("");
  const [mine, setMine] = useState(false);
  const [search, setSearch] = useState("");
  const list = useTabPieces(tab, status, channel);
  const me = useMe();
  const all = list.data?.rows ?? [];
  const q = search.trim().toLowerCase();
  const rows = all.filter((row) => (!mine || row.waiting_on_id === me.data?.id) && (!q || row.title.toLowerCase().includes(q)));
  const shown = counts[tab] != null && !status && !channel && !list.isLoading && !list.isError ? { ...counts, [tab]: all.length } : counts; // a tab's number is the rows it shows
  const groups = tab === "ready" ? [...new Set(rows.map((r) => r.channel ?? "No channel"))].sort() : [""]; // Ready to publish is grouped by where it goes: the channel
  const piece = params.get("piece");
  const navigate = useNavigate();
  const team = useListTeamMembers();
  const [adding, setAdding] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(params.get("dialog") === "approvals"); // the Control panel links here
  // The ONE link shape is /marketing/pieces?tab=<tab>&piece=<id>. The piece's own page opens (the Publish card is on it; read only, with the reason, when it is with another reviewer), and the list stays behind it under its own tab, so Back returns to it. No tab has a side panel.
  useEffect(() => {
    if (!piece) return;
    navigate(`/marketing/pieces?tab=${tab}`, { replace: true });
    navigate(`/marketing/pieces/${piece}`);
  }, [piece, tab, navigate]);
  if (piece) return <Skeleton className="m-4 h-24" />;
  return (
    <Page>
      <PageHeader title="Review and publish" description="Review and approve pieces, then make the approved ones live. Open a piece to work on it."
        actions={<div className="flex gap-2">
          {me.data?.is_admin ? <Button size="sm" onClick={() => setSettingsOpen(true)}><Settings2 /> Approval settings</Button> : null}
          <Button size="sm" variant="primary" onClick={() => setAdding(true)}><Plus /> New piece</Button>
        </div>} />
      <div className="min-h-full min-w-0 bg-surface-overlay p-4 md:p-6">
        <div className="flex min-w-0 flex-col gap-3">
          <div role="tablist" aria-label="Pieces" className="flex flex-wrap gap-1.5">
            {TABS.map((t) => (
              <button key={t.key} type="button" role="tab" aria-selected={tab === t.key} onClick={() => setParams(t.key === "review" ? {} : { tab: t.key }, { replace: true })}
                className={`rounded-full border px-3 py-1 text-xs ${tab === t.key ? "border-accent bg-accent/10 font-medium text-fg" : "border-line-subtle bg-surface text-fg-muted hover:text-fg"}`}>
                {t.label}{shown[t.key] != null ? <span className="ml-1 tabular-nums text-fg-subtle">{shown[t.key]}</span> : null}
              </button>
            ))}
          </div>
          {(
            <>
              <div className="flex flex-wrap items-center gap-2">
                <SearchInput aria-label="Search pieces" placeholder="Search pieces" value={search} onChange={setSearch} />
                {tab === "all" ? <Select className="w-auto" aria-label="Where it is" value={status} onChange={(event) => setStatus(event.target.value as PieceStatus | "")}>
                  <option value="">Where: anywhere</option>
                  {STATES.map((s) => <option key={s} value={s}>{STATUS[s].label}</option>)}
                </Select> : null}
                <Select className="w-auto" aria-label="Channel" value={channel} onChange={(event) => setChannel(event.target.value)}>
                  <option value="">All channels</option>
                  {(list.data?.channels ?? []).map((c) => <option key={c} value={c}>{c}</option>)}
                </Select>
                {tab === "all" ? <Select className="w-auto" aria-label="Waiting on" value={mine ? "me" : ""} onChange={(event) => setMine(event.target.value === "me")}>
                  <option value="">Waiting on: anyone</option>
                  <option value="me">Waiting on me</option>
                </Select> : null}
                <span className="text-xs text-fg-muted">{rows.length} of {all.length} pieces</span>
              </div>
              {list.isLoading ? <Skeleton className="h-24 w-full" /> : null}
              {list.isError ? <ErrorState title="Pieces isn't open to you yet" description="Ask an admin to turn the new flow on for your channels." /> : null}
              {!list.isLoading && !list.isError && all.length === 0 && !status && !channel ? <EmptyState title={EMPTY[tab]} /> : null}
              {!list.isLoading && !list.isError && rows.length === 0 && (all.length > 0 || status || channel) ? <EmptyState title="No piece matches" description="Change a filter to see more." /> : null}
              {groups.map((group) => (
              <div key={group} className="flex flex-col gap-2">
              {group ? <h3 className="text-sm font-medium">{group}</h3> : null}
              <ul className="flex flex-col gap-2" aria-label={group ? `Pieces for ${group}` : "Pieces"}>
                {rows.filter((row) => !group || (row.channel ?? "No channel") === group).map((row) => (
                  <li key={row.piece_id} className="min-w-0 overflow-hidden rounded-lg border border-line-subtle bg-surface">
                    <Link to={rowTarget(row)} className="flex min-w-0 flex-wrap items-center justify-between gap-2 break-words px-3 py-2.5 hover:bg-surface-overlay">
                      <span className="flex min-w-0 flex-col">
                        <span className="font-medium">{row.title}{row.is_test ? <Tag color="gray" className="ml-2">Test</Tag> : null}</span>
                        <span className="text-xs text-fg-muted">{kindLabel(row.kind)}{row.channel ? ` · ${row.channel}` : ""}{row.author ? ` · ${row.author}` : ""}</span>
                      </span>
                      <span className="flex flex-wrap items-center gap-2 text-xs text-fg-muted">
                        {row.waiting_on && row.status !== "posted" ? <span>Waiting on {row.waiting_on}</span> : null}
                        <span>{formatDateTime(row.updated_at)}</span>
                        <Tag color={(STATUS[row.status] ?? { color: "gray" }).color}>{(STATUS[row.status] ?? { label: row.status }).label}</Tag>
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
              </div>
              ))}
            </>
          )}
        </div>
      </div>
      {adding ? <NewPieceDialog team={team.data} onClose={() => setAdding(false)} onMade={(id) => { setAdding(false); navigate(`/marketing/pieces?tab=review&piece=${id}`); }} /> : null}
      {settingsOpen ? <ApprovalSettingsDialog team={team.data} onClose={() => setSettingsOpen(false)} /> : null}
    </Page>
  );
}
