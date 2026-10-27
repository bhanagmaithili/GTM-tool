import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { ArrowLeft, Info, Linkedin, Plus } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { getGetAccountSummaryQueryKey, getListAccountsQueryKey } from "@/shared/api/generated/accounts/accounts";
import type { CompanyCandidateRead } from "@/shared/api/generated/model";
import { addCompanies, searchCompanies, useGetProspectingSource } from "@/shared/api/generated/prospecting/prospecting";
import { isApiError } from "@/shared/api/http";
import { formatNumber, humanize } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Badge, Button, Card, DataTable, EmptyState, Page, PageHeader, Pagination, toast } from "@/shared/ui";
import { CompanyCriteriaForm, type Criteria } from "./CompanyCriteriaForm";

const PER_PAGE = 25;
const SEARCH_KEY = "prospecting-company-search";

function Checkbox({ checked, disabled, label, onChange }: { checked: boolean; disabled?: boolean; label: string; onChange: (checked: boolean) => void }) {
  return (
    <input
      type="checkbox"
      aria-label={label}
      className="h-4 w-4 accent-accent"
      checked={checked}
      disabled={disabled}
      onChange={(event) => onChange(event.target.checked)}
    />
  );
}

export function FindCompaniesPage() {
  const queryClient = useQueryClient();
  const { data: me } = useMe();
  const source = useGetProspectingSource({ query: { staleTime: 5 * 60_000 } });
  const [criteria, setCriteria] = useState<Criteria | null>(null);
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<Map<string, CompanyCandidateRead>>(new Map());
  const [enrich, setEnrich] = useState(true);

  const results = useQuery({
    queryKey: [SEARCH_KEY, criteria, page],
    queryFn: ({ signal }) => searchCompanies({ ...criteria, page, per_page: PER_PAGE }, { signal }),
    enabled: criteria !== null,
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
    retry: false,
  });

  const add = useMutation({
    mutationFn: () =>
      addCompanies({
        enrich,
        companies: [...selected.values()].map(({ name, domain, website, linkedin_url, source_id }) => ({
          name,
          domain,
          website,
          linkedin_url,
          source_id,
        })),
      }),
    onSuccess: (result) => {
      const parts = [`Added ${result.created} account${result.created === 1 ? "" : "s"}`];
      if (result.skipped_existing) parts.push(`${result.skipped_existing} already in the CRM`);
      toast.success(parts.join("; ") + (enrich && result.created ? ". Enriching them now." : "."));
      setSelected(new Map());
      for (const key of [[SEARCH_KEY], getListAccountsQueryKey(), getGetAccountSummaryQueryKey()]) {
        void queryClient.invalidateQueries({ queryKey: key });
      }
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't add the companies"),
  });

  const rows = results.data?.items;
  const selectable = useMemo(() => (rows ?? []).filter((row) => !row.account_id), [rows]);
  const allOnPage = selectable.length > 0 && selectable.every((row) => selected.has(row.domain));

  const toggle = (row: CompanyCandidateRead, on: boolean) =>
    setSelected((current) => {
      const next = new Map(current);
      if (on) next.set(row.domain, row);
      else next.delete(row.domain);
      return next;
    });

  const columns = useMemo<ColumnDef<CompanyCandidateRead, unknown>[]>(
    () => [
      {
        id: "select",
        header: () => (
          <Checkbox
            label="Select every new company on this page"
            checked={allOnPage}
            disabled={selectable.length === 0}
            onChange={(on) => selectable.forEach((row) => toggle(row, on))}
          />
        ),
        cell: ({ row: { original } }) => (
          <Checkbox
            label={`Select ${original.name}`}
            checked={selected.has(original.domain)}
            disabled={Boolean(original.account_id)}
            onChange={(on) => toggle(original, on)}
          />
        ),
      },
      {
        id: "company",
        header: "Company",
        cell: ({ row: { original } }) => (
          <div className="min-w-48">
            <div className="font-medium text-fg">{original.name}</div>
            <a href={original.website ?? `https://${original.domain}`} target="_blank" rel="noreferrer" className="text-xs text-accent hover:underline">
              {original.domain}
            </a>
          </div>
        ),
      },
      {
        id: "linkedin",
        header: "LinkedIn",
        cell: ({ row: { original } }) =>
          original.linkedin_url ? (
            <a href={original.linkedin_url} target="_blank" rel="noreferrer" aria-label={`${original.name} on LinkedIn`} className="text-fg-muted hover:text-accent">
              <Linkedin className="h-4 w-4" />
            </a>
          ) : (
            "—"
          ),
      },
      { id: "founded", header: "Founded", cell: ({ row: { original } }) => original.founded_year ?? "—" },
      {
        id: "crm",
        header: "In CRM",
        cell: ({ row: { original } }) =>
          original.account_id ? (
            <Link to={`/accounts/${original.account_id}`} className="text-sm text-accent hover:underline">
              Open account
            </Link>
          ) : (
            <Badge tone="success">New</Badge>
          ),
      },
    ],
    [allOnPage, selectable, selected],
  );

  if (me && !me.is_admin) {
    return (
      <Page className="p-4 md:p-6">
        <EmptyState
          title="Only admins can add companies for now"
          description="Ask an admin to add the companies you want to work, or open an account to enrich it."
          action={<Button asChild><Link to="/accounts">Back to accounts</Link></Button>}
        />
      </Page>
    );
  }

  return (
    <Page className="p-4 md:p-6">
      <PageHeader
        eyebrow={
          <Link to="/accounts" className="inline-flex items-center gap-1 hover:text-fg">
            <ArrowLeft className="h-3.5 w-3.5" /> Accounts
          </Link>
        }
        title="Find companies"
        description="Search for companies that fit, pick the ones worth working, and add them as accounts. New accounts are enriched and ICP-scored for you."
      />

      {source.data?.is_demo ? (
        <div role="note" className="flex items-start gap-2 rounded-xl border border-warning bg-warning-soft px-4 py-3 text-sm text-fg">
          <Info aria-hidden className="mt-0.5 h-4 w-4 shrink-0 text-warning" />
          <span>
            <strong>Sample data.</strong> No Apollo API key is set here, so results are made-up companies on .example domains.
            Add an Apollo key to search real companies.
          </span>
        </div>
      ) : null}

      <Card>
        <div className="p-4">
          <CompanyCriteriaForm
            busy={results.isFetching}
            onSearch={(next) => {
              setCriteria(next);
              setPage(1);
            }}
          />
        </div>
      </Card>

      {criteria ? (
        <Card className="flex min-h-0 flex-col">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line-subtle px-4 py-3">
            <div className="text-sm text-fg-muted">
              {results.data
                ? `${formatNumber(results.data.total)} compan${results.data.total === 1 ? "y" : "ies"} found ${
                    source.data?.is_demo ? "in sample data" : `in ${humanize(source.data?.name)}`
                  }`
                : "Searching…"}
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <label className="inline-flex items-center gap-2 text-sm text-fg">
                <Checkbox label="Enrich after adding" checked={enrich} onChange={setEnrich} /> Enrich after adding
              </label>
              <Button variant="primary" size="sm" disabled={selected.size === 0} loading={add.isPending} onClick={() => add.mutate()}>
                <Plus className="h-3.5 w-3.5" /> Add {selected.size || ""} to accounts
              </Button>
            </div>
          </div>
          <DataTable
            columns={columns}
            rows={rows}
            getRowId={(row) => row.domain}
            isLoading={results.isLoading}
            error={results.error}
            onRetry={() => void results.refetch()}
            empty={<EmptyState title="No companies match" description="Try fewer keywords or a wider size range." />}
          />
          <Pagination
            total={Math.min(results.data?.total ?? 0, 500 * PER_PAGE)}
            limit={PER_PAGE}
            offset={(page - 1) * PER_PAGE}
            onOffsetChange={(offset) => setPage(Math.floor(offset / PER_PAGE) + 1)}
          />
        </Card>
      ) : (
        <EmptyState
          title="Describe the companies you're after"
          description="Combine industry keywords, locations and company size. Companies already in the CRM are marked so you don't add them twice."
        />
      )}
    </Page>
  );
}

export default FindCompaniesPage;
