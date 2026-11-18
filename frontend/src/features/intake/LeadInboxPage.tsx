import { keepPreviousData } from "@tanstack/react-query";
import { Building2, Gauge, Handshake, Inbox, Upload, UserPlus, Users } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { decideInboundLead, overturnNotAFit, useGetLeadInbox } from "@/shared/api/generated/intake/intake";
import type { GetLeadInboxParams, GetLeadInboxStatus, InboundLead } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { useNow } from "@/shared/lib/useNow";
import { useAuth } from "@/shared/session/auth";
import { useMarketingLinks } from "@/features/marketing/useMarketingLinks";
import { Button, EmptyState, ErrorState, IconMark, Input, Page, PageHeader, SearchInput, Segmented, Select, Skeleton, Tabs, TabsList, TabsTrigger, toast, Toolbar } from "@/shared/ui";
import { AcceptLeadDialog } from "./AcceptLeadDialog";
import { AddLeadDialog } from "./AddLeadDialog";
import { ImportListDialog } from "./ImportListDialog";
import { LinkedinFormUploadDialog } from "./LinkedinFormUploadDialog";
import { IMPORTANCE_FILTERS } from "./side";
import { LeadHistoryDialog } from "./LeadHistoryDialog";
import { PartnerAcceptDialog } from "./PartnerAcceptDialog";
import { LeadRow, type LeadAction } from "./LeadRow";
import { RejectLeadDialog } from "./RejectLeadDialog";
import { SideDialog } from "./SideDialog";
import type { InboxSide, SidedLead } from "./side";
import { useInboxAccess, useRefreshInbox } from "./useInbox";

const STATUSES: { value: GetLeadInboxStatus; label: string }[] = [
  { value: "pending", label: "Waiting" },
  { value: "marketing_lead", label: "Marketing leads" },
  { value: "converted", label: "Converted" },
  { value: "not_a_fit", label: "Not a fit" },
  { value: "accepted", label: "Accepted" },
  { value: "rejected", label: "Rejected" },
  { value: "duplicate", label: "Duplicates" },
  { value: "test", label: "Tests" },
];

/** Every inbound lead (website forms, LinkedIn lead forms, event lists) waits here until marketing accepts or rejects it. */
export default function LeadInboxPage() {
  return <LeadInbox workspace="sales" />;
}

/**
 * The inbox in one workspace. Sales shows the leads on the Sales side (and those never asked about a side) with an
 * Unclear queue for "Which side?"; Partnerships shows only the partnership leads. Every request says which, so a
 * partnership lead never lands in the Sales list.
 */
export function LeadInbox({ workspace }: { workspace: "sales" | "partner" }) {
  const partner = workspace === "partner";
  const now = useNow();
  const [params, setParams] = useSearchParams();
  const status = (STATUSES.find((s) => s.value === params.get("status"))?.value ?? "pending") as GetLeadInboxStatus;
  const q = params.get("q") ?? "";
  const company = params.get("company") ?? "";
  const designation = params.get("designation") ?? "";
  const from = params.get("from") ?? "";
  const to = params.get("to") ?? "";
  const importance = params.get("importance") ?? "";
  const sort = params.get("sort") === "importance" ? "importance" : "newest";
  const queue = !partner && params.get("side") === "unclear" ? "unclear" : "sales";
  const side: InboxSide = partner ? "partnership" : queue;
  const unclear = useGetLeadInbox({ side: "unclear", status: "pending", limit: 1 } as GetLeadInboxParams, { query: { staleTime: 60_000, enabled: !partner } }).data?.counts?.pending ?? 0;
  const inbox = useGetLeadInbox({ side, status, q: q || undefined, company: company || undefined, designation: designation || undefined, date_from: from || undefined, date_to: to || undefined, importance: importance || undefined, sort: sort === "importance" ? "importance" : undefined, limit: 100 } as GetLeadInboxParams, { query: { placeholderData: keepPreviousData } });
  const links = useMarketingLinks();
  const { isImpersonating, impersonatedUser } = useAuth();
  const access = useInboxAccess(inbox.data);
  // The same in the Sales, Marketing and Partnerships tabs: whoever the server names an approver works the inbox, and the writes run as Sales on the server (acts_in_sales), so nothing refuses them from the Marketing header.
  const { admin, addsMarketingLeads, triage } = access;
  // Adding one lead by hand is open to whoever the server lets work the inbox, in Marketing too (it runs as Sales); deciding on leads and importing stay Sales-only.
  const canAdd = !partner && access.triage;
  const refresh = useRefreshInbox();
  const [open, setOpen] = useState<{ kind: "accept" | "reject" | "history" | "side"; lead: InboundLead } | null>(null);
  const [importing, setImporting] = useState(false);
  const [linkedin, setLinkedin] = useState(false);
  const [adding, setAdding] = useState(false);
  const set = (key: string, value: string | null) =>
    setParams((current) => {
      const next = new URLSearchParams(current);
      if (value) next.set(key, value);
      else next.delete(key);
      return next;
    });

  const act = async (lead: InboundLead, action: LeadAction) => {
    if (action === "accept" || action === "reject" || action === "history" || action === "side") return setOpen({ kind: action, lead });
    try {
      if (action === "overturn") {
        const outcome = await overturnNotAFit(lead.id);
        toast.success(outcome.result === "assigned" ? "Overturned: it has an SDR now" : "Overturned: it follows the fit path");
        return await refresh();
      }
      await decideInboundLead(
        lead.id,
        action === "duplicate" ? { status: "duplicate", reason: lead.prospect ? "Already a prospect" : "Duplicate", prospect_id: lead.prospect?.id ?? null } : { status: "pending" },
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
    setAdding(false);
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
        title={partner ? "Partnership leads" : "Lead inbox"}
        description={
          partner
            ? "Marketing leads that look like partners: SIs, consultancies, technology and referral partners. Accepting one adds it to Partnerships, never to Sales."
            : "Leads from the website, LinkedIn lead forms and event lists. Nothing reaches the CRM until someone accepts it."
        }
        actions={
          <>
            {partner ? (
              <Button asChild size="sm" variant="ghost">
                <Link to="/partners/accounts">
                  <Handshake /> Partner accounts
                </Link>
              </Button>
            ) : (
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
                  <Link to={links.dashboard}>
                    <Gauge /> Marketing dashboard
                  </Link>
                </Button>
              </>
            )}
            {canAdd ? (
              <Button size="sm" onClick={() => setAdding(true)}>
                <UserPlus /> Add lead
              </Button>
            ) : null}
            {triage && !partner ? (
              <Button size="sm" variant="primary" onClick={() => setImporting(true)}>
                <Upload /> Import a list
              </Button>
            ) : null}
            {triage && !partner ? (
              <Button size="sm" onClick={() => setLinkedin(true)}>
                <Upload /> LinkedIn form CSV
              </Button>
            ) : null}
          </>
        }
      />
      {isImpersonating ? (
        <p role="status" className="px-4 py-2 text-sm text-fg-muted md:px-6">
          Viewing as {impersonatedUser?.name ?? "someone"}: decisions are off while you view as someone. Stop viewing as them to accept, reject or choose a side.
        </p>
      ) : null}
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
        {partner ? null : (
          <Segmented
            label="Which leads"
            options={[
              { value: "sales", label: "Sales leads", hint: "Leads on the Sales side, and leads nobody has asked about a side" },
              { value: "unclear", label: unclear ? `Unclear ${unclear}` : "Unclear", hint: "The qualifier couldn't tell: choose Sales or Partnership" },
            ]}
            value={queue}
            onChange={(value) => set("side", value === "unclear" ? "unclear" : null)}
          />
        )}
        <SearchInput
          value={q}
          onChange={(value) => set("q", value || null)}
          placeholder="Search names, emails, companies, forms"
          aria-label="Search the inbox"
          className="w-full sm:w-80"
        />
        <Input value={company} onChange={(event) => set("company", event.target.value || null)} placeholder="Company" aria-label="Filter by company" className="w-full sm:w-44" />
        <Input value={designation} onChange={(event) => set("designation", event.target.value || null)} placeholder="Designation" aria-label="Filter by designation" className="w-full sm:w-44" />
        <Select aria-label="Filter by importance" value={importance} onChange={(event) => set("importance", event.target.value || null)} className="w-full sm:w-40">
          <option value="">Any importance</option>
          {IMPORTANCE_FILTERS.map((option) => (
            <option key={option.value} value={option.value}>{option.label}</option>
          ))}
        </Select>
        <Select aria-label="Sort leads" value={sort} onChange={(event) => set("sort", event.target.value === "importance" ? "importance" : null)} className="w-full sm:w-44">
          <option value="newest">Newest first</option>
          <option value="importance">Most important first</option>
        </Select>
        <Input type="date" value={from} onChange={(event) => set("from", event.target.value || null)} aria-label="Arrived from" className="w-full sm:w-40" />
        <Input type="date" value={to} onChange={(event) => set("to", event.target.value || null)} aria-label="Arrived until" className="w-full sm:w-40" />
      </Toolbar>
      <div className="px-4 py-4 md:px-6">
        {inbox.isLoading ? (
          <Skeleton className="h-64" />
        ) : inbox.error ? (
          <ErrorState title="The inbox didn't load" action={<Button onClick={() => void inbox.refetch()}>Retry</Button>} />
        ) : !items.length ? (
          <EmptyState
            icon={Inbox}
            title={partner && status === "pending" && !q ? "No partnership leads waiting" : q || company || designation || from || to || importance ? "No leads match" : status === "pending" ? "No leads waiting" : `No ${STATUSES.find((s) => s.value === status)?.label.toLowerCase()} leads`}
            description={
              status === "pending" && !q && !company && !designation && !importance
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
              <LeadRow key={lead.id} lead={lead} now={now} canTriage={triage} partner={partner} on={(action) => void act(lead, action)} />
            ))}
          </ul>
        )}
      </div>
      {open?.kind === "accept" && partner ? <PartnerAcceptDialog lead={open.lead} onClose={() => setOpen(null)} onDone={() => void done()} /> : null}
      {open?.kind === "side" ? <SideDialog lead={open.lead as SidedLead} onClose={() => setOpen(null)} onDone={() => void done()} /> : null}
      {open?.kind === "accept" && !partner ? <AcceptLeadDialog lead={open.lead} admin={addsMarketingLeads} onClose={() => setOpen(null)} onDone={() => void done()} /> : null}
      {open?.kind === "history" ? <LeadHistoryDialog lead={open.lead} onClose={() => setOpen(null)} /> : null}
      {open?.kind === "reject" ? <RejectLeadDialog word={partner ? "Not a fit" : "Reject"} lead={open.lead} onClose={() => setOpen(null)} onDone={() => void done()} /> : null}
      {adding ? (
        <AddLeadDialog
          onClose={() => setAdding(false)}
          onDone={() => void done()}
          onExisting={(found) => {
            setAdding(false);
            setParams((current) => {
              const next = new URLSearchParams(current);
              ["company", "designation", "from", "to", "importance", "sort"].forEach((key) => next.delete(key));
              next.set("q", found.email);
              if (found.status && found.status !== "pending" && STATUSES.some((s) => s.value === found.status)) next.set("status", found.status);
              else next.delete("status");
              return next;
            });
          }}
        />
      ) : null}
      {linkedin ? <LinkedinFormUploadDialog onClose={() => setLinkedin(false)} onDone={() => (setLinkedin(false), void done())} /> : null}
      {importing ? <ImportListDialog onClose={() => setImporting(false)} onDone={() => void done()} /> : null}
    </Page>
  );
}
