import { useState } from "react";
import { Link } from "react-router-dom";

import { formatDateTime } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { EmptyState, ErrorState, Field, Page, PageHeader, Select, Skeleton, Tag } from "@/shared/ui";
import { kindLabel, STATUS } from "../review/pieces";
import { type PieceStatus, usePiecesList } from "../piecepage/piecesListApi";

const STATES: PieceStatus[] = ["draft", "in_review", "sent_back", "approved", "posted"];

/** Content > Pieces (Phase 1): every piece of the channels on the new flow, by where it is. Dropdown filters, no tabs. A row opens the piece page, where review and approval happen. Read only; nothing is posted or sent from here. */
export default function PiecesPage() {
  const [status, setStatus] = useState<PieceStatus | "">("");
  const [channel, setChannel] = useState("");
  const [mine, setMine] = useState(false);
  const list = usePiecesList(status, channel);
  const me = useMe();
  const rows = (list.data?.rows ?? []).filter((row) => !mine || row.waiting_on_id === me.data?.id);
  return (
    <Page>
      <PageHeader title="Pieces" description="Every piece by where it is. Open one to review and approve it." />
      <div className="flex flex-col gap-3 p-4 md:px-6">
        <div className="flex flex-wrap gap-3">
          <Field label="Where it is" className="w-48">
            <Select value={status} onChange={(event) => setStatus(event.target.value as PieceStatus | "")}>
              <option value="">Everywhere</option>
              {STATES.map((s) => <option key={s} value={s}>{STATUS[s].label}</option>)}
            </Select>
          </Field>
          <Field label="Channel" className="w-56">
            <Select value={channel} onChange={(event) => setChannel(event.target.value)}>
              <option value="">All channels</option>
              {(list.data?.channels ?? []).map((c) => <option key={c} value={c}>{c}</option>)}
            </Select>
          </Field>
          <Field label="Waiting on" className="w-48">
            <Select value={mine ? "me" : ""} onChange={(event) => setMine(event.target.value === "me")}>
              <option value="">Anyone</option>
              <option value="me">Me</option>
            </Select>
          </Field>
        </div>
        {list.isLoading ? <Skeleton className="h-24 w-full" /> : null}
        {list.isError ? <ErrorState title="Pieces isn't open to you yet" description="Ask an admin to turn the new flow on for your channels." /> : null}
        {!list.isLoading && !list.isError && rows.length === 0 ? <EmptyState title="No pieces here" description="Pieces of channels on the new flow show here." /> : null}
        <ul className="flex flex-col gap-2">
          {rows.map((row) => (
            <li key={row.piece_id}>
              <Link to={`/marketing/pieces/${row.piece_id}`} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line p-3 hover:bg-surface-muted">
                <span className="flex flex-col">
                  <span className="font-medium">{row.title}</span>
                  <span className="text-sm text-fg-muted">{kindLabel(row.kind)}{row.channel ? ` · ${row.channel}` : ""}{row.author ? ` · ${row.author}` : ""}</span>
                </span>
                <span className="flex items-center gap-2 text-sm text-fg-muted">
                  {row.waiting_on && row.status !== "posted" ? <span>Waiting on {row.waiting_on}</span> : null}
                  <span>{formatDateTime(row.updated_at)}</span>
                  <Tag color={(STATUS[row.status] ?? { color: "gray" }).color}>{(STATUS[row.status] ?? { label: row.status }).label}</Tag>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </Page>
  );
}
