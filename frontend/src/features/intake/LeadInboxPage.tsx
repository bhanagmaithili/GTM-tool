import { keepPreviousData } from "@tanstack/react-query";
import { Building2, Gauge, Inbox, Upload, Users } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { decideInboundLead, useGetLeadInbox } from "@/shared/api/generated/intake/intake";
import type { GetLeadInboxStatus, InboundLead } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { useNow } from "@/shared/lib/useNow";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, SearchInput, Skeleton, Tabs, TabsList, TabsTrigger, toast, Toolbar } from "@/shared/ui";
import { AcceptLeadDialog } from "./AcceptLeadDialog";
import { ImportListDialog } from "./ImportListDialog";
import { LeadRow } from "./LeadRow";
import { RejectLeadDialog } from "./RejectLeadDialog";
import { useInboxAccess, useRefreshInbox } from "./useInbox";

const STATUSES: { value: GetLeadInboxStatus; label: string }[] = [
  { value: "pending", label: "Waiting" },
  { value: "accepted", label: "Accepted" },
  { value: "rejected", label: "Rejected" },
  { value: "duplicate", label: "Duplicates" },
  { value: "test", label: "Tests" },
];

/** Every inbound lead (website forms, LinkedIn lead forms, event lists) waits here until marketing accepts or rejects it. */
export default function LeadInboxPage() {
  const now = useNow();
  const [params, setParams] = useSearchParams();
  const status = (STATUSES.find((s) => s.value === params.get("status"))?.value ?? "pending") as GetLeadInboxStatus;
  const q = params.get("q") ?? "";
  const inbox = useGetLeadInbox({ status, q: q || undefined, limit: 100 }, { query: { placeholderData: keepPreviousData } });
  const { admin, addsMarketingLeads, triage } = useInboxAccess(inbox.data);
  const refresh = useRefreshInbox();
  const [open, setOpen] = useState<{ kind: "accept" | "reject"; lead: InboundLead } | null>(null);
  const [importing, setImporting] = useState(false);
  const set = (key: string, value: string | null) =>
    setParams((current) => {
      const next = new URLSearchParams(current);
      if (value) next.set(key, value);
      else next.delete(key);
      return next;
    });

  const act = async (lead: InboundLead, action: "accept" | "reject" | "duplicate" | "reopen") => {
    if (action === "accept" || action === "reject") return setOpen({ kind: action, lead });
    try {
      await decideInboundLead(
        lead.id,
        action === "duplicate" ? { status: "duplicate", reason: "Already a prospect", prospect_id: lead.prospect?.id ?? null } : { status: "pending" },
      );
      toast.success(action === "duplicate" ? "Marked as a duplicate" : "Back in the inbox");
      await refresh();
    } catch (problem) {
      toast.error(isApiError(problem) ? problem.message : "That didn't work. Try again.");
    }
  };
  const done = async () => {
    setOpen(null);
    setImporting(false);
    await refresh();
  };
  const counts = inbox.data?.counts ?? {};
  const items = inbox.data?.items ?? [];

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Inbox />
          </IconMark>
        }
        title="Lead inbox"
        description="Leads from the website, LinkedIn lead forms and event lists. Nothing reaches the CRM until someone accepts it."
        actions={
          <>
            <Button asChild size="sm" variant="ghost">
              <Link to="/accounts?origin=marketing">
                <Building2 /> Accounts
              </Link>
            </Button>
            <Button asChild size="sm" variant="ghost">
              <Link to="/prospects?origin=marketing">
                <Users /> Prospects
              </Link>
            </Button>
            <Button asChild size="sm" variant="ghost">
              <Link to="/marketing-dashboard">
                <Gauge /> Marketing dashboard
              </Link>
            </Button>
            {triage ? (
              <Button size="sm" variant="primary" onClick={() => setImporting(true)}>
                <Upload /> Import a list
              </Button>
            ) : null}
          </>
        }
      />
      <Tabs value={status} onValueChange={(value) => set("status", value === "pending" ? null : value)}>
        <TabsList className="overflow-x-auto px-4 whitespace-nowrap md:px-6 [&>*]:shrink-0">
          {STATUSES.map((s) => (
            <TabsTrigger key={s.value} value={s.value}>
              {s.label} <span className="text-fg-subtle tabular-nums">{counts[s.value] ?? 0}</span>
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>
      <Toolbar>
        <SearchInput
          value={q}
          onChange={(value) => set("q", value || null)}
          placeholder="Search names, emails, companies, forms"
          aria-label="Search the inbox"
          className="w-full sm:w-80"
        />
      </Toolbar>
      <div className="px-4 py-4 md:px-6">
        {inbox.isLoading ? (
          <Skeleton className="h-64" />
        ) : inbox.error ? (
          <ErrorState title="The inbox didn't load" action={<Button onClick={() => void inbox.refetch()}>Retry</Button>} />
        ) : !items.length ? (
          <EmptyState
            icon={Inbox}
            title={q ? "No leads match" : status === "pending" ? "No leads waiting" : `No ${STATUSES.find((s) => s.value === status)?.label.toLowerCase()} leads`}
            description={
              status === "pending" && !q
                ? admin
                  ? "Connect the website forms and LinkedIn lead forms with a key from Settings → Integrations, or import an event list."
                  : "New leads from the website, LinkedIn and events show up here."
                : undefined
            }
            action={
              status === "pending" && !q && admin ? (
                <Button asChild>
                  <Link to="/settings/integrations">Set up a sender</Link>
                </Button>
              ) : null
            }
          />
        ) : (
          <ul className="divide-y divide-line-subtle overflow-hidden rounded-lg border border-line">
            {items.map((lead) => (
              <LeadRow key={lead.id} lead={lead} now={now} canTriage={triage} on={(action) => void act(lead, action)} />
            ))}
          </ul>
        )}
      </div>
      {open?.kind === "accept" ? <AcceptLeadDialog lead={open.lead} admin={addsMarketingLeads} onClose={() => setOpen(null)} onDone={() => void done()} /> : null}
      {open?.kind === "reject" ? <RejectLeadDialog lead={open.lead} onClose={() => setOpen(null)} onDone={() => void done()} /> : null}
      {importing ? <ImportListDialog onClose={() => setImporting(false)} onDone={() => void done()} /> : null}
    </Page>
  );
}
