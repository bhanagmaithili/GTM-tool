import { useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { MoreHorizontal, Pause, Play, UserMinus } from "lucide-react";
import { useCallback, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import type { PersonRow, SequenceDetail } from "@/shared/api/generated/model";
import {
  getGetSequenceDetailQueryKey,
  getListSequencePeopleQueryKey,
  usePauseEnrollment,
  useRemoveEnrollment,
  useResumeEnrollment,
  useListSequencePeople,
} from "@/shared/api/generated/sequences/sequences";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { formatDateTime, formatNumber, formatRelative } from "@/shared/lib/format";
import { TagFilter } from "@/features/tags/TagFilter";
import { DesignationFilter } from "@/features/people/DesignationFilter";
import { blankDesignation, designationParams } from "@/features/people/designation";
import { useDebounced } from "@/shared/lib/useDebounced";
import { useNow } from "@/shared/lib/useNow";
import { Button, DataTable, EmptyState, Menu, MenuContent, MenuItem, MenuTrigger, MultiSelect, Pagination, Person, SearchInput, Segmented, Tag, toast } from "@/shared/ui";
import { enrollmentTag, toneOf } from "./labels";
import { MissingData, type Missing } from "./MissingData";
import { PeopleBulkBar } from "./PeopleBulkBar";
import { usePeopleSelection, withId, type PeopleFilters } from "./usePeopleSelection";
import { ValidateFlagged } from "./ValidateFlagged";

const PAGE_SIZE = 100;
const FILTERS = [
  { value: "all", label: "All" },
  { value: "active", label: "In progress" },
  { value: "paused", label: "Paused" },
  { value: "completed", label: "Finished" },
  { value: "stopped", label: "Stopped" },
  { value: "removed", label: "Taken out" },
] as const;
type Filter = (typeof FILTERS)[number]["value"];

function RowActions({ row, reviewed, onDone }: { row: PersonRow; reviewed: boolean; onDone: () => void }) {
  const options = { mutation: { onSuccess: onDone, onError: (error: unknown) => toast.error(isApiError(error) ? error.message : "That didn't work") } };
  const pause = usePauseEnrollment(options);
  const resume = useResumeEnrollment(options);
  const remove = useRemoveEnrollment(options);
  // Someone who hasn't started (waiting for room, or held back by something else) is still in the campaign: they can be taken out, so they can go into another one. Pausing is for those already running.
  if (row.status !== "active" && row.status !== "paused" && row.status !== "queued") return null;
  const name = row.prospect.name;
  return (
    <Menu>
      <MenuTrigger asChild>
        <Button size="icon-sm" variant="ghost" aria-label={`Actions for ${name}`}>
          <MoreHorizontal />
        </Button>
      </MenuTrigger>
      <MenuContent>
        {reviewed || row.status === "queued" ? null : row.status === "active" ? (
          <MenuItem onSelect={() => pause.mutate({ enrollmentId: row.enrollment_id }, { onSuccess: () => toast.success(`Paused ${name}`) })}>
            <Pause /> Pause
          </MenuItem>
        ) : (
          <MenuItem onSelect={() => resume.mutate({ enrollmentId: row.enrollment_id }, { onSuccess: () => toast.success(`Resumed ${name}`) })}>
            <Play /> Resume
          </MenuItem>
        )}
        <MenuItem className="text-danger" onSelect={() => remove.mutate({ enrollmentId: row.enrollment_id }, { onSuccess: () => toast.success(`Took ${name} out`) })}>
          <UserMinus /> Take out of the sequence
        </MenuItem>
      </MenuContent>
    </Menu>
  );
}

/** Everyone who has been in the sequence: where they are, what's next, who sends, and how they replied. */
export function PeopleTab({ detail, onEnroll }: { detail: SequenceDetail; onEnroll?: () => void }) {
  const queryClient = useQueryClient();
  const now = useNow();
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const search = useDebounced(query.trim(), 300);
  const [whose, setWhose] = useState<"all" | "mine">("all");
  const [ae, setAe] = useState<string[]>([]);
  const [sdr, setSdr] = useState<string[]>([]);
  const [rep, setRep] = useState<string[]>([]);
  const [designation, setDesignation] = useState(blankDesignation);
  const [tag, setTag] = useState<string[]>([]);
  // The My Day notice and the admin email open this tab with ?missing=phone or linkedin already on.
  const [urlParams] = useSearchParams();
  const [missing, setMissing] = useState<Missing>(() => (urlParams.get("missing") === "phone" ? "phone" : urlParams.get("missing") === "linkedin" ? "linkedin" : null));
  const team = useListTeamMembers({ query: { staleTime: 5 * 60_000 } }).data ?? [];
  // The Head of Sales can be an account's AE too; anyone can be the rep sending.
  const options = (roles: string[] | null) => team.filter((member) => !roles || roles.includes(member.role)).map((member) => ({ value: member.id, label: member.name }));
  // One page at a time; every choice below applies to everyone in the campaign, and going back to the first page when one changes.
  const [offset, setOffset] = useState(0);
  const first = <T,>(set: (value: T) => void) => (value: T) => {
    set(value);
    setOffset(0);
  };
  // Every choice in force, in one object: the list reads it, and so does "select all that match", so a new filter only has to be added here.
  const filters: PeopleFilters = { status: filter === "all" ? undefined : filter, q: search || undefined, ...(whose === "mine" ? { mine: true } : {}), ...(ae.length ? { ae } : {}), ...(sdr.length ? { sdr } : {}), ...(rep.length ? { rep } : {}), ...designationParams(designation), ...(tag.length ? { tag } : {}), ...(missing ? { missing } : {}) };
  const people = useListSequencePeople(detail.id, { limit: PAGE_SIZE, offset, ...filters });
  const rows = useMemo(() => withId(people.data?.items), [people.data?.items]);
  const total = people.data?.total ?? rows?.length ?? 0;
  const selection = usePeopleSelection(detail.id, rows, total, filters);
  const refresh = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: getListSequencePeopleQueryKey(detail.id) });
    void queryClient.invalidateQueries({ queryKey: getGetSequenceDetailQueryKey(detail.id) });
  }, [queryClient, detail.id]);
  const counts = people.data?.counts ?? detail.people;
  const countOf = (value: Filter) => (value === "all" ? Object.values(counts).reduce((sum, n) => sum + (n ?? 0), 0) : (counts[value] ?? 0));

  const columns = useMemo<ColumnDef<PersonRow, unknown>[]>(
    () => [
      {
        id: "person",
        header: "Person",
        meta: { sticky: true, className: "min-w-56" },
        cell: ({ row: { original: r } }) => (
          <span className="flex min-w-0 flex-col py-1">
            <Link to={`/prospects/${r.prospect.id}?tab=outreach`} className="truncate font-medium text-fg hover:underline">
              {r.prospect.name}
            </Link>
            <span className="truncate text-xs text-fg-subtle">{[r.title, r.account].filter(Boolean).join(" · ") || " "}</span>
          </span>
        ),
      },
      {
        id: "status",
        header: "Status",
        cell: ({ row: { original: r } }) => (
          <span className="flex flex-col items-start gap-0.5">
            <Tag color={enrollmentTag(r).color} dot>
              {enrollmentTag(r).label}
            </Tag>
            {r.status === "queued" && r.waiting_note ? <span className="max-w-72 whitespace-normal text-xs text-fg-subtle">{r.waiting_note}</span> : null}
            {r.stop_label ? <span className="text-xs text-fg-subtle">{r.stop_label}</span> : null}
            {r.moved_note ? <span className="text-xs text-fg-subtle">{r.moved_note}</span> : null}
          </span>
        ),
      },
      { id: "step", header: "Step", meta: { className: "whitespace-nowrap tabular-nums" }, cell: ({ row: { original: r } }) => (r.total ? `${r.step} of ${r.total}` : "—") },
      {
        id: "next",
        header: "Next",
        meta: { className: "min-w-40" },
        cell: ({ row: { original: r } }) =>
          r.next_label ? (
            <span className="flex flex-col">
              <span className="truncate text-fg">{r.next_label}</span>
              <span className="text-xs text-fg-subtle">{formatDateTime(r.next_at)}</span>
            </span>
          ) : (
            <span className="text-fg-subtle">—</span>
          ),
      },
      { id: "sender", header: "Sends as", cell: ({ row: { original: r } }) => <Person name={r.sender?.name} /> },
      {
        id: "reply",
        header: "Reply",
        cell: ({ row: { original: r } }) => {
          const tone = toneOf(r.reply_tone);
          if (!r.replied_at) return <span className="text-fg-subtle">—</span>;
          return tone ? <Tag color={tone.color}>{tone.label}</Tag> : <span className="text-fg-muted">{formatRelative(r.replied_at, now)}</span>;
        },
      },
      { id: "added", header: "Added", cell: ({ row: { original: r } }) => <span className="text-fg-muted">{formatRelative(r.enrolled_at, now)}</span> },
      { id: "actions", header: "", meta: { className: "w-10" }, cell: ({ row: { original: r } }) => <RowActions row={r} reviewed={Boolean(detail.reviewed)} onDone={refresh} /> },
    ],
    [now, refresh, detail.reviewed],
  );

  return (
    <div className="flex flex-col">
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-2 md:px-6">
        <div className="max-w-full overflow-x-auto">
          <Segmented
            label="Show"
            value={filter}
            onChange={first(setFilter)}
            options={FILTERS.map((option) => ({ value: option.value, label: `${option.label} ${formatNumber(countOf(option.value))}` }))}
          />
        </div>
        <Segmented label="Whose" options={[{ value: "all", label: "All" }, { value: "mine", label: "Mine" }]} value={whose} onChange={first(setWhose)} />
        <MultiSelect label="AE" options={options(["ae", "sales_head"])} value={ae} onChange={first(setAe)} />
        <MultiSelect label="SDR" options={options(["sdr"])} value={sdr} onChange={first(setSdr)} />
        <MultiSelect label="Rep" options={options(null)} value={rep} onChange={first(setRep)} />
        <TagFilter value={tag} onChange={first(setTag)} />
        <DesignationFilter value={designation} onChange={first(setDesignation)} />
        <SearchInput value={query} onChange={first(setQuery)} placeholder="Search people or companies" aria-label="Search people" className="w-full sm:w-64" />
        <ValidateFlagged sequenceId={detail.id} />
        <MissingData sequenceId={detail.id} picked={missing} onPick={first(setMissing)} />
      </div>
      {selection.canSelectAll || selection.isAll ? (
        <p className="border-b border-line bg-surface-subtle px-4 py-1.5 text-sm text-fg-muted md:px-6">
          {selection.isAll ? `All ${formatNumber(total)} people who match are selected. ` : `All ${rows?.length ?? 0} on this page are selected. `}
          <button type="button" className="font-medium text-accent hover:underline" onClick={selection.isAll ? selection.clear : selection.selectAll}>
            {selection.isAll ? "Clear selection" : `Select all ${formatNumber(total)} who match`}
          </button>
        </p>
      ) : null}
      <DataTable
        columns={columns}
        rows={rows}
        selection={selection.tableSelection}
        getRowId={(row) => row.enrollment_id}
        isLoading={people.isLoading}
        error={people.error}
        onRetry={() => void people.refetch()}
        skeletonRows={6}
        empty={
          <EmptyState
            title={search || filter !== "all" ? "No one matches" : "No one's in this sequence yet"}
            description={search || filter !== "all" ? undefined : "Add people from here, from a prospect's page, or pick several on Prospects and use Add to a sequence."}
            action={!search && filter === "all" && onEnroll ? <Button onClick={onEnroll}>Add people</Button> : undefined}
          />
        }
      />
      <PeopleBulkBar sequenceId={detail.id} selection={selection} onDone={refresh} />
      {people.data && (people.data.total ?? 0) > PAGE_SIZE ? <Pagination total={people.data.total ?? 0} limit={PAGE_SIZE} offset={offset} onOffsetChange={setOffset} /> : null}
    </div>
  );
}
