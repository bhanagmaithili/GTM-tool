import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CircleCheck, ListChecks, RefreshCw } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { isApiError } from "@/shared/api/http";
import { healthReport, type HealthReport } from "@/shared/api/legacyAccounts";
import { formatNumber, formatRelative } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Button, Card, Dialog, EmptyState, ErrorState, IconMark, Page, PageHeader, Skeleton, Tag, toast } from "@/shared/ui";
import { useRefreshAccounts } from "../useRefreshAccounts";
import { domainFixes, gapFix, moveFix, sdrFixes, type Fix } from "./fixes";
import { splitMisattached, withoutRows } from "./review";

const FIRST = 200;
const ALL = 2000;

interface Item {
  key: string;
  account: { id: string; name: string };
  detail: ReactNode;
  fixes: Fix[];
}

function Section({ title, blurb, total, items, onFix, onLoadAll }: { title: string; blurb: string; total: number; items: Item[]; onFix: (fix: Fix) => void; onLoadAll?: () => void }) {
  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-line-subtle px-4 py-3">
        <div className="min-w-0">
          <h2 className="flex items-center gap-2 text-sm font-medium text-fg">
            {title} <Tag>{formatNumber(total)}</Tag>
          </h2>
          <p className="mt-0.5 text-xs text-fg-muted">{blurb}</p>
        </div>
        {onLoadAll && items.length < total ? (
          <Button size="sm" variant="ghost" onClick={onLoadAll}>
            Showing {formatNumber(items.length)}: load all
          </Button>
        ) : null}
      </div>
      {items.length ? (
        <ul className="divide-y divide-line-subtle">
          {items.map((item) => (
            <li key={item.key} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2.5 text-sm">
              <div className="min-w-0 flex-1 basis-64">
                <Link to={`/accounts/${item.account.id}`} className="font-medium text-fg hover:underline">
                  {item.account.name}
                </Link>
                <div className="text-fg-muted">{item.detail}</div>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {item.fixes.map((fix, index) => (
                  <Button key={fix.label} size="sm" variant={index ? "ghost" : "secondary"} onClick={() => onFix(fix)}>
                    {fix.label}
                  </Button>
                ))}
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <p className="flex items-center gap-2 px-4 py-3 text-sm text-success">
          <CircleCheck aria-hidden className="size-4" /> Nothing to review here.
        </p>
      )}
    </Card>
  );
}

/** Admins' data-quality queue: owner conflicts, domains an account is missing, prospects on the wrong account. */
export function NeedsReviewPage() {
  const { data: me } = useMe();
  const queryClient = useQueryClient();
  const refresh = useRefreshAccounts();
  const [limit, setLimit] = useState(FIRST);
  const [pending, setPending] = useState<Fix | null>(null);
  const queryKey = ["accounts-health", limit];
  const report = useQuery({ queryKey, queryFn: () => healthReport(limit), enabled: Boolean(me?.is_admin) });
  const apply = useMutation({
    mutationFn: (fix: Fix) => fix.run(),
    onSuccess: (message, fix) => {
      queryClient.setQueryData<HealthReport>(queryKey, (current) =>
        current ? withoutRows(current, { sdr: (key) => key === fix.resolves.sdr, prospects: fix.resolves.prospects, domains: fix.resolves.domains }) : current,
      );
      refresh();
      toast.success(message);
      setPending(null);
      // A fix can change other rows too (an account's new SDR shows on its other conflicts).
      void report.refetch();
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "That fix didn't go through"),
  });
  const r = report.data;
  const split = useMemo(() => splitMisattached(r?.misattached.rows ?? []), [r]);

  if (me && !me.is_admin) return <EmptyState title="Admins only" description="The data-quality queue is for admins." />;
  const loadAll = limit < ALL ? () => setLimit(ALL) : undefined;

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <ListChecks />
          </IconMark>
        }
        title="Needs review"
        description={r ? `Data-quality report, generated ${formatRelative(r.generated_at)}. Fixes apply straight away.` : "Owner conflicts, missing domains and prospects on the wrong account."}
        actions={
          <>
            <Button asChild size="sm" variant="ghost">
              <Link to="/accounts">
                <ArrowLeft /> Accounts
              </Link>
            </Button>
            <Button size="sm" loading={report.isFetching} onClick={() => void report.refetch()}>
              <RefreshCw /> Run again
            </Button>
          </>
        }
      />
      <div className="flex flex-col gap-4 px-4 py-4 md:px-6">
        {report.isLoading ? (
          Array.from({ length: 3 }, (_, index) => <Skeleton key={index} className="h-40" />)
        ) : report.error || !r ? (
          <ErrorState title="The report didn't run" action={<Button onClick={() => void report.refetch()}>Retry</Button>} />
        ) : (
          <>
            <Section
              title="SDR conflicts"
              blurb="The account's SDR and its prospects' SDR disagree. Pick whichever is right."
              total={r.sdr_conflicts.total}
              onFix={setPending}
              onLoadAll={loadAll}
              items={r.sdr_conflicts.rows.map((row) => ({
                key: `${row.company_id}:${row.contact_sdr_id}`,
                account: { id: row.company_id, name: row.company_name },
                detail: `Account: ${row.company_sdr_name ?? "nobody"} · ${row.prospect_count} prospect${row.prospect_count === 1 ? "" : "s"}: ${row.contact_sdr_name ?? "nobody"}`,
                fixes: sdrFixes(row),
              }))}
            />
            <Section
              title="Missing domains"
              blurb="Prospects whose email domain no account claims, on an account that's probably its parent or new brand. One click covers them all."
              total={r.misattached.alias_gap_total}
              onFix={setPending}
              onLoadAll={loadAll}
              items={split.gaps.map((gap) => ({
                key: gap.key,
                account: { id: gap.accountId, name: gap.accountName },
                detail: `${gap.domain} · ${gap.prospects.length} prospect${gap.prospects.length === 1 ? "" : "s"} (account is on ${gap.accountDomain ?? "no domain"})`,
                fixes: [gapFix(gap)],
              }))}
            />
            <Section
              title="Prospects on the wrong account"
              blurb="Another live account owns this prospect's email domain. Check before moving them."
              total={r.misattached.misattached_total}
              onFix={setPending}
              onLoadAll={loadAll}
              items={split.misattached.map((row) => ({
                key: row.contact_id,
                account: { id: row.current_company_id, name: row.current_company_name ?? "Unnamed account" },
                detail: `${row.contact_name || row.contact_email} (${row.contact_domain}) · ${row.domain_owner_name ?? "another account"} owns that domain`,
                fixes: [moveFix(row)].filter((fix): fix is Fix => fix !== null),
              }))}
            />
            <Section
              title="Domain corrections"
              blurb="Most of the account's prospects email from a different domain than the account's own."
              total={r.domain_corrections.total}
              onFix={setPending}
              onLoadAll={loadAll}
              items={r.domain_corrections.rows.map((row) => ({
                key: row.company_id,
                account: { id: row.company_id, name: row.company_name },
                detail: `${row.current_domain} → ${row.suggested_domain} (${row.evidence_count} prospects)${row.suggested_domain_taken ? " · another account already uses it: merge them instead" : ""}`,
                fixes: domainFixes(row),
              }))}
            />
          </>
        )}
      </div>
      <Dialog
        open={pending !== null}
        onOpenChange={(open) => !open && setPending(null)}
        title={pending?.label ?? ""}
        description={pending?.explain}
        footer={
          <>
            <Button onClick={() => setPending(null)}>Cancel</Button>
            <Button variant="primary" loading={apply.isPending} onClick={() => pending && apply.mutate(pending)}>
              Apply fix
            </Button>
          </>
        }
      >
        {null}
      </Dialog>
    </Page>
  );
}

export default NeedsReviewPage;
