import { useState } from "react";
import { Link } from "react-router-dom";

import { formatDateTime } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { EmptyState, ErrorState, Page, PageHeader, SearchInput, Select, Skeleton, Tag } from "@/shared/ui";
import { kindLabel, STATUS } from "../review/pieces";
import { type PieceStatus, usePiecesList } from "../piecepage/piecesListApi";

const STATES: PieceStatus[] = ["draft", "in_review", "sent_back", "approved", "posted"];

/** Content > Pieces (Phase 1): every piece of the channels on the new flow, by where it is. Dropdown filters, no tabs. A row opens the piece page, where review and approval happen. Read only; nothing is posted or sent from here. */
export default function PiecesPage() {
  const [status, setStatus] = useState<PieceStatus | "">("");
  const [channel, setChannel] = useState("");
  const [mine, setMine] = useState(false);
  const [search, setSearch] = useState("");
  const list = usePiecesList(status, channel);
  const me = useMe();
  const all = list.data?.rows ?? [];
  const q = search.trim().toLowerCase();
  const rows = all.filter((row) => (!mine || row.waiting_on_id === me.data?.id) && (!q || row.title.toLowerCase().includes(q)));
  return (
    <Page>
      <PageHeader title="Pieces" description="Every piece by where it is. Open one to review and approve it." />
      <div className="min-h-full min-w-0 bg-surface-overlay p-4 md:p-6">
        <div className="flex min-w-0 flex-col gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <SearchInput aria-label="Search pieces" placeholder="Search pieces" value={search} onChange={setSearch} />
            <Select className="w-auto" aria-label="Where it is" value={status} onChange={(event) => setStatus(event.target.value as PieceStatus | "")}>
              <option value="">Where: anywhere</option>
              {STATES.map((s) => <option key={s} value={s}>{STATUS[s].label}</option>)}
            </Select>
            <Select className="w-auto" aria-label="Channel" value={channel} onChange={(event) => setChannel(event.target.value)}>
              <option value="">All channels</option>
              {(list.data?.channels ?? []).map((c) => <option key={c} value={c}>{c}</option>)}
            </Select>
            <Select className="w-auto" aria-label="Waiting on" value={mine ? "me" : ""} onChange={(event) => setMine(event.target.value === "me")}>
              <option value="">Waiting on: anyone</option>
              <option value="me">Waiting on me</option>
            </Select>
            <span className="text-xs text-fg-muted">{rows.length} of {all.length} pieces</span>
          </div>
          {list.isLoading ? <Skeleton className="h-24 w-full" /> : null}
          {list.isError ? <ErrorState title="Pieces isn't open to you yet" description="Ask an admin to turn the new flow on for your channels." /> : null}
          {!list.isLoading && !list.isError && all.length === 0 && !status && !channel ? <EmptyState title="No pieces yet. Pieces appear here when a channel on the new flow starts one." /> : null}
          {!list.isLoading && !list.isError && rows.length === 0 && (all.length > 0 || status || channel) ? <EmptyState title="No piece matches" description="Change a filter to see more." /> : null}
          <ul className="flex flex-col gap-2" aria-label="Pieces">
            {rows.map((row) => (
              <li key={row.piece_id} className="min-w-0 overflow-hidden rounded-lg border border-line-subtle bg-surface">
                <Link to={`/marketing/pieces/${row.piece_id}`} className="flex min-w-0 flex-wrap items-center justify-between gap-2 break-words px-3 py-2.5 hover:bg-surface-overlay">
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
      </div>
    </Page>
  );
}
