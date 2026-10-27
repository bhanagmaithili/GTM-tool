import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CircleCheck, Info, Mail, Phone, Plus } from "lucide-react";
import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { getGetAccountQueryKey, getListAccountsQueryKey } from "@/shared/api/generated/accounts/accounts";
import type { PersonCandidateRead } from "@/shared/api/generated/model";
import { addPeople, searchPeople } from "@/shared/api/generated/prospecting/prospecting";
import { isApiError } from "@/shared/api/http";
import { formatNumber } from "@/shared/lib/format";
import { Avatar, Button, Dialog, EmptyState, ErrorState, Pagination, Skeleton, Tag, toast } from "@/shared/ui";
import { AccountSearch } from "./AccountSearch";
import { PeopleCriteria, type Criteria } from "./PeopleCriteria";
import { useRefreshProspects } from "./useRefreshProspects";

const PER_PAGE = 25;
const ADD_BATCH = 50;
const SEARCH_KEY = "people-search";
const NO_CRITERIA: Criteria = { titles: [], seniorities: [], locations: [], keywords: null };

interface Target {
  id: string;
  name: string;
}

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Find people at this account; without one, the sheet asks which account first. */
  account?: Target;
  /** A search to start from, e.g. the titles for a buying role the account is missing. */
  initialCriteria?: Partial<Criteria>;
}

interface Added {
  created: number;
  prospectIds: string[];
  notes: string[];
}

interface CandidateProps {
  person: PersonCandidateRead;
  checked: boolean;
  onToggle: (on: boolean) => void;
  /** Leaving for a prospect's page closes the sheet. */
  onLeave: () => void;
}

function Candidate({ person, checked, onToggle, onLeave }: CandidateProps) {
  const name = `${person.first_name} ${person.last_name}`.trim();
  return (
    <li className="flex items-center gap-3 px-3 py-2">
      <input
        type="checkbox"
        aria-label={`Select ${name}`}
        checked={checked}
        disabled={Boolean(person.prospect_id)}
        onChange={(event) => onToggle(event.target.checked)}
        className="size-3.5 accent-accent"
      />
      <Avatar name={name} />
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-medium text-fg">{name}</span>
        <span className="block truncate text-xs text-fg-muted">{person.title ?? "No title"}</span>
      </span>
      <span className="flex shrink-0 items-center gap-1.5 text-fg-subtle">
        {person.has_email ? <Mail aria-label="Has a work email" className="size-3.5" /> : null}
        {person.has_phone ? <Phone aria-label="Has a phone number" className="size-3.5" /> : null}
        {person.prospect_id ? (
          <Link to={`/prospects/${person.prospect_id}`} onClick={onLeave} className="ml-1">
            <Tag color="green">In CRM</Tag>
          </Link>
        ) : null}
      </span>
    </li>
  );
}

/** Find the right people at an account and add them as prospects, owned like the account. */
export function FindPeopleSheet({ open, onOpenChange, account: given, initialCriteria }: Props) {
  const navigate = useNavigate();
  const location = useLocation();
  const queryClient = useQueryClient();
  const refresh = useRefreshProspects();
  const [account, setAccount] = useState<Target | null>(given ?? null);
  const [criteria, setCriteria] = useState<Criteria>({ ...NO_CRITERIA, ...initialCriteria });
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<Map<string, PersonCandidateRead>>(new Map());
  // Said inside the sheet: it's modal, so a toast's button behind it can't be clicked.
  const [added, setAdded] = useState<Added | null>(null);

  const results = useQuery({
    queryKey: [SEARCH_KEY, account?.id, criteria, page],
    queryFn: ({ signal }) => searchPeople({ account_id: account?.id ?? "", ...criteria, page, per_page: PER_PAGE }, { signal }),
    enabled: Boolean(account),
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
    retry: false,
  });
  const demo = results.data?.source.is_demo;

  const add = useMutation({
    mutationFn: async () => {
      const ids = [...selected.keys()];
      const totals = { created: 0, skipped: 0, not_found: 0, prospect_ids: [] as string[] };
      for (let start = 0; start < ids.length; start += ADD_BATCH) {
        const result = await addPeople({ account_id: account?.id ?? "", source_ids: ids.slice(start, start + ADD_BATCH) });
        totals.created += result.created;
        totals.skipped += result.skipped;
        totals.not_found += result.not_found;
        totals.prospect_ids.push(...result.prospect_ids);
      }
      return totals;
    },
    onSuccess: (result) => {
      const notes = [
        result.skipped ? `${result.skipped} already prospects` : "",
        result.not_found ? `${result.not_found} couldn't be revealed` : "",
      ].filter(Boolean);
      setAdded({ created: result.created, prospectIds: result.prospect_ids, notes });
      setSelected(new Map());
      refresh();
      void queryClient.invalidateQueries({ queryKey: [SEARCH_KEY] });
      void queryClient.invalidateQueries({ queryKey: getListAccountsQueryKey() });
      if (account) void queryClient.invalidateQueries({ queryKey: getGetAccountQueryKey(account.id) });
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't add those people"),
  });

  const toggle = (person: PersonCandidateRead, on: boolean) =>
    setSelected((current) => {
      const next = new Map(current);
      if (on) next.set(person.source_id, person);
      else next.delete(person.source_id);
      return next;
    });

  const rows = results.data?.items ?? [];
  const accountPage = account ? `/accounts/${account.id}` : null;
  const go = (to: string) => {
    onOpenChange(false);
    navigate(to);
  };

  return (
    <Dialog
      side="right"
      open={open}
      onOpenChange={onOpenChange}
      title={account ? `Find people at ${account.name}` : "Find people"}
      description={account ? "Names stay partly hidden until you add someone; searching is free." : "Pick the account to search."}
      footer={
        account ? (
          <>
            <span className="mr-auto self-center text-xs text-fg-muted">
              {demo ? "Sample data: nothing is charged." : "Adding reveals each person's work email: 1 data credit each."}
            </span>
            <Button variant="primary" disabled={selected.size === 0} loading={add.isPending} onClick={() => add.mutate()}>
              <Plus /> Add {selected.size || ""} as prospects
            </Button>
          </>
        ) : undefined
      }
    >
      {!account ? (
        <AccountSearch onPick={(picked) => setAccount({ id: picked.id, name: picked.name })} />
      ) : (
        <div className="flex flex-col gap-4">
          {given ? null : (
            <button
              type="button"
              onClick={() => {
                setAccount(null);
                setSelected(new Map());
                setAdded(null);
                setPage(1);
              }}
              className="inline-flex items-center gap-1 self-start text-sm text-fg-muted hover:text-fg"
            >
              <ArrowLeft className="size-3.5" /> Another account
            </button>
          )}
          {demo ? (
            <div role="note" className="flex items-start gap-2 rounded-lg border border-warning bg-warning-soft px-3 py-2 text-sm text-fg">
              <Info aria-hidden className="mt-0.5 size-4 shrink-0 text-warning" />
              <span>Sample people: no Apollo key is set here. Add one to search real people.</span>
            </div>
          ) : null}
          <PeopleCriteria
            busy={results.isFetching}
            initial={criteria}
            onSearch={(next) => {
              setCriteria(next);
              setPage(1);
            }}
          />
          {added ? (
            <div role="status" className="flex flex-wrap items-center gap-2 rounded-lg border border-success bg-success-soft px-3 py-2 text-sm text-fg">
              <CircleCheck aria-hidden className="size-4 shrink-0 text-success" />
              <span className="min-w-0 flex-1">
                Added {formatNumber(added.created)} prospect{added.created === 1 ? "" : "s"}, owned like the account
                {added.notes.length ? ` · ${added.notes.join(" · ")}` : ""}
              </span>
              {added.created === 1 && added.prospectIds[0] ? (
                <Button size="xs" onClick={() => go(`/prospects/${added.prospectIds[0]}`)}>
                  Open
                </Button>
              ) : accountPage && location.pathname !== accountPage && added.created ? (
                <Button size="xs" onClick={() => go(`${accountPage}?tab=prospects`)}>
                  View on account
                </Button>
              ) : null}
            </div>
          ) : null}
          <div className="flex items-center justify-between text-sm text-fg-muted">
            <span>{results.data ? `${formatNumber(results.data.total)} people found` : "Searching…"}</span>
            {selected.size ? <span className="font-medium text-fg">{selected.size} selected</span> : null}
          </div>
          {results.isLoading ? (
            <div className="flex flex-col gap-2">
              {Array.from({ length: 6 }, (_, index) => (
                <Skeleton key={index} className="h-11" />
              ))}
            </div>
          ) : results.error ? (
            <ErrorState
              title={isApiError(results.error) ? results.error.message : "Couldn't search people"}
              action={<Button onClick={() => void results.refetch()}>Try again</Button>}
            />
          ) : rows.length === 0 ? (
            <EmptyState title="No one matches" description="Try fewer titles, or clear the seniority." />
          ) : (
            <div className="overflow-hidden rounded-lg border border-line">
              <ul className="divide-y divide-line-subtle">
                {rows.map((person) => (
                  <Candidate
                    key={person.source_id}
                    person={person}
                    checked={selected.has(person.source_id)}
                    onToggle={(on) => toggle(person, on)}
                    onLeave={() => onOpenChange(false)}
                  />
                ))}
              </ul>
              <Pagination
                total={Math.min(results.data?.total ?? 0, 500 * PER_PAGE)}
                limit={PER_PAGE}
                offset={(page - 1) * PER_PAGE}
                onOffsetChange={(offset) => setPage(Math.floor(offset / PER_PAGE) + 1)}
              />
            </div>
          )}
        </div>
      )}
    </Dialog>
  );
}
