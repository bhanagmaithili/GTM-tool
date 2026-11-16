import { useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Library, Plus } from "lucide-react";
import { useState } from "react";

import {
  getGetDirectoryListingQueryKey,
  getGetDirectoryReferralsQueryKey,
  getListDirectoryListingsQueryKey,
  useArchiveDirectoryListing,
  useGetDirectoryListing,
  useGetDirectoryReferrals,
  useListDirectoryListings,
  useMakeDirectoryListingPiece,
} from "@/shared/api/generated/directories/directories";
import type { DirectoryListing } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { formatDate } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Segmented, Skeleton, Tag, toast } from "@/shared/ui";
import { ListingDialog } from "./ListingDialog";
import { PostedDialog } from "./PostedDialog";
import { sideLabel, statusOf } from "./listings";

const FILTERS = [
  { value: "all", label: "All" },
  { value: "not_listed", label: "Not listed" },
  { value: "drafting", label: "Drafting" },
  { value: "in_review", label: "In review" },
  { value: "posted", label: "Posted" },
  { value: "live_checked_failed", label: "Live check failed" },
] as const;

const pieceLine = (piece: NonNullable<DirectoryListing["piece"]>) =>
  piece.status === "in_review" ? `In review${piece.step ? `, ${piece.step}` : ""}${piece.waiting_on ? ` (waiting on ${piece.waiting_on.name})` : ""}` : piece.status === "posted" ? "Posted" : piece.status === "approved" ? "Approved, ready to post" : piece.status === "sent_back" ? "Sent back" : "Draft";

function History({ id }: { id: string }) {
  const detail = useGetDirectoryListing(id, { query: { staleTime: 10_000 } });
  if (detail.isLoading) return <Skeleton className="h-10" />;
  const events = detail.data?.events ?? [];
  return events.length === 0 ? (
    <p className="text-sm text-fg-muted">No history yet.</p>
  ) : (
    <ul className="flex flex-col gap-1 text-sm text-fg-muted">
      {events.map((event) => (
        <li key={event.id}>
          {formatDate(event.created_at)} · {event.by?.name ?? "The weekly check"} · {event.body ?? event.kind}
        </li>
      ))}
    </ul>
  );
}

/** Partner directories and marketplaces: where Beacon is listed, who owns each listing, its tracked link, its approval and live check, and the leads and sessions each brings. The CRM lists nothing: a person does. */
export function DirectoriesPage() {
  const queryClient = useQueryClient();
  const me = useMe().data;
  const team = useListTeamMembers({ query: { staleTime: 300_000 } }).data;
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["value"]>("all");
  const [editing, setEditing] = useState<DirectoryListing | "new" | null>(null);
  const [posting, setPosting] = useState<DirectoryListing | null>(null);
  const [history, setHistory] = useState<string | null>(null);
  const [showArchived, setShowArchived] = useState(false);
  const listings = useListDirectoryListings({ ...(filter === "all" ? {} : { status: filter }), include_archived: showArchived }, { query: { staleTime: 30_000 } });
  const referrals = useGetDirectoryReferrals({ days: 30 }, { query: { staleTime: 60_000 } });
  const makePiece = useMakeDirectoryListingPiece();
  const archive = useArchiveDirectoryListing();
  const byListing = new Map((referrals.data?.items ?? []).map((item) => [item.listing_id, item]));

  const refresh = (id?: string) => {
    for (const key of [getListDirectoryListingsQueryKey(), getGetDirectoryReferralsQueryKey(), ...(id ? [getGetDirectoryListingQueryKey(id)] : [])]) void queryClient.invalidateQueries({ queryKey: key });
  };
  const run = async (work: () => Promise<unknown>, done: string, id: string) => {
    try {
      await work();
      toast.success(done);
      refresh(id);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };
  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      toast.success("Tracked link copied");
    } catch {
      toast.error("Couldn't copy. Select the link and copy it by hand");
    }
  };

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Library />
          </IconMark>
        }
        title="Partner directories"
        description="Directories and marketplaces where Beacon is listed. Each has an owner, a tracked link, an approval and a weekly live check. Nothing is posted from the CRM."
        actions={
          <Button size="sm" variant="primary" onClick={() => setEditing("new")}>
            <Plus /> Add a directory
          </Button>
        }
      />
      <div className="flex flex-col gap-4 px-4 py-5 md:px-6">
        <section aria-label="Referrals by listing" className="rounded-lg border border-border bg-surface px-4 py-3">
          <p className="text-sm text-fg-muted">
            <span className="text-2xl font-semibold tabular-nums text-fg">{referrals.data?.total_leads ?? 0}</span> leads and{" "}
            <span className="font-semibold tabular-nums text-fg">{referrals.data?.total_sessions ?? 0}</span> website sessions from listings in the last 30 days
            {referrals.data && referrals.data.other_leads > 0 ? ` · ${referrals.data.other_leads} more tagged as a directory but matching no row here` : ""}
          </p>
        </section>
        <div className="flex flex-wrap items-center gap-3">
          <Segmented label="Show" options={FILTERS.map((item) => ({ ...item }))} value={filter} onChange={setFilter} />
          <label className="flex items-center gap-2 text-sm text-fg-muted">
            <input type="checkbox" checked={showArchived} onChange={(event) => setShowArchived(event.target.checked)} /> Show archived
          </label>
        </div>
        {listings.isLoading ? (
          <Skeleton className="h-48" />
        ) : listings.error || !listings.data ? (
          <ErrorState title="Couldn't load the directories" />
        ) : listings.data.length === 0 ? (
          <EmptyState title="Nothing here" description="Add a directory or marketplace where Beacon should be listed." />
        ) : (
          <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-border bg-surface">
            {listings.data.map((row) => {
              const status = statusOf(row.status);
              const numbers = byListing.get(row.id);
              return (
                <li key={row.id} className="flex flex-col gap-2 px-4 py-3">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="font-medium break-words">{row.name}</span>
                    <Tag color={status.color}>{status.label}</Tag>
                    <Tag color="gray">{sideLabel(row.side)}</Tag>
                    {row.archived ? <Tag color="gray">Archived</Tag> : null}
                  </span>
                  <span className="text-sm text-fg-muted">
                    {row.owner ? `${row.owner.name} owns it` : "Nobody owns it yet"}
                    {row.posted_at ? ` · posted ${formatDate(row.posted_at)}` : ""}
                    {numbers ? ` · ${numbers.leads} leads, ${numbers.sessions ?? "no"} sessions (30 days)` : ""}
                  </span>
                  {row.listing_url ? (
                    <a href={row.listing_url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 self-start text-sm text-accent underline break-all">
                      Our listing <ExternalLink className="size-3.5" aria-hidden />
                    </a>
                  ) : null}
                  {row.tracked_link ? (
                    <span className="flex flex-wrap items-center gap-2 text-sm">
                      <span className="text-fg-muted">Tracked link:</span>
                      <code className="break-all rounded bg-surface-raised px-2 py-1 text-xs">{row.tracked_link}</code>
                      <Button size="xs" onClick={() => void copy(row.tracked_link ?? "")}>
                        Copy tracked link
                      </Button>
                    </span>
                  ) : (
                    <span className="text-sm text-fg-muted">Add our page the listing links to, and the tracked link appears here.</span>
                  )}
                  {row.piece ? <span className="text-sm text-fg-muted">Listing text: {pieceLine(row.piece)}</span> : null}
                  {row.last_check_at ? (
                    <span className="text-sm text-fg-muted">
                      Weekly check {formatDate(row.last_check_at)}: {row.last_check_ok ? "still live" : "check failed"}
                      {row.last_check_ok === false && row.status === "posted" ? " (it stays Posted)" : ""}
                      {row.last_check_note ? `, ${row.last_check_note}` : ""}
                    </span>
                  ) : null}
                  {row.check_failed_at && row.last_check_ok ? <span className="text-sm text-fg-muted">A check failed on {formatDate(row.check_failed_at)}.</span> : null}
                  {row.notes ? <span className="rounded-md bg-surface-raised px-3 py-2 text-sm whitespace-pre-wrap break-words">{row.notes}</span> : null}
                  <span className="flex flex-wrap gap-2">
                    {row.status !== "posted" && !row.archived ? (
                      <Button size="sm" variant="primary" onClick={() => setPosting(row)}>
                        Mark as posted
                      </Button>
                    ) : null}
                    {!row.piece && !row.archived ? (
                      <Button size="sm" disabled={makePiece.isPending} onClick={() => void run(() => makePiece.mutateAsync({ listingId: row.id }), "Listing text made; send it for review in Review & send", row.id)}>
                        Make the listing text
                      </Button>
                    ) : null}
                    <Button size="sm" onClick={() => setEditing(row)}>
                      Change
                    </Button>
                    {!row.archived ? (
                      <Button size="sm" disabled={archive.isPending} onClick={() => void run(() => archive.mutateAsync({ listingId: row.id }), "Archived", row.id)}>
                        Archive
                      </Button>
                    ) : null}
                    <Button size="sm" onClick={() => setHistory(history === row.id ? null : row.id)}>
                      {history === row.id ? "Hide history" : "History"}
                    </Button>
                  </span>
                  {history === row.id ? <History id={row.id} /> : null}
                </li>
              );
            })}
          </ul>
        )}
      </div>
      {editing ? <ListingDialog listing={editing === "new" ? undefined : editing} team={team} meId={me?.id} onClose={() => setEditing(null)} /> : null}
      {posting ? (
        <PostedDialog
          listingId={posting.id}
          current={posting.listing_url}
          onClose={() => setPosting(null)}
          onDone={() => {
            const id = posting.id;
            setPosting(null);
            refresh(id);
          }}
        />
      ) : null}
    </Page>
  );
}

export default DirectoriesPage;
