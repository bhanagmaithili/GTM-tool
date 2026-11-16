import { cn } from "@/shared/lib/cn";
import { Card, CardBody, CardHeader } from "@/shared/ui";

const CYCLE = [
  ["Plan here", "Rakesh and Raghav set goals, channels, owners and rhythm on each motion page."],
  ["Items go to owners", "Each channel produces action items that land on the owner's own CRM page."],
  ["Owners execute", "They post, publish, send and tick off from My day, Tasks, Review and send, Sequences and Events."],
  ["Execution reports back", "Done, late, published links, leads and meetings flow into the motion page without anyone typing a report."],
  ["Friday review", "Set the verdict, close experiments, change the plan. The change reaches owners as new or moved items."],
];
const KINDS: [string, string, string, string][] = [
  ["Recurring content (LinkedIn posts, newsletter)", "Sequences tab: a content sequence, each run puts steps in Review and send", "Needs build", "Runs on time or late, published links, reach and leads"],
  ["One-off content (pillar page, comparison page, case study)", "Review and send, in the content owner's queue", "Needs build", "Published link, date, then reach and leads by piece"],
  ["Task (site fix, list upkeep, set-up work)", "My day and Tasks of the owner", "Exists: Marketing tasks can stand alone", "Done on time or late, by owner"],
  ["Outreach play", "Sequences, with the account owner as sender", "Exists", "Replies, meetings, pipeline"],
  ["Event work", "Events checklist; each item becomes a task for its owner", "Partly built: items do not become tasks yet", "Checklist progress, meetings, leads, spend"],
  ["Lead capture", "Marketing inbound, from website and LinkedIn forms", "Exists, but no form is connected", "Leads with source, time to first touch"],
  ["Paid and outside tools", "Run in the tool; numbers pulled into the motion page", "Needs build", "Spend, leads, mentions, clicks"],
  ["Approvals and overdue", "Raghav's My day", "Needs build", "Time to approve, items escalated"],
];
const SPLIT: [string, string, string][] = [
  ["Audits and checks", "The audit itself: what to look at, the rules, the report", "Run audit button, schedule, findings stored as action items"],
  ["Content", "Research from the theme, brief, draft, claims and naming check", "Theme request task, Sequences, Review and send, approvals, mark as posted"],
  ["Plan and tasks", "Proposing next week's plan and next plays", "Motions, channels, action items, owners, due dates, overdue and escalation"],
  ["Results", "Reading tool numbers and writing the weekly review", "Lead source, funnel and pipeline numbers; the Control panel pages"],
  ["Events", "Checklist proposal, account fit scoring, briefs, post-event review", "Event record, checklist, documents, approvals, passes, lead capture"],
];
const OWNS: [string, string, string][] = [
  ["Harika", "All content: company and founder posts, articles, newsletter, case studies, page copy. Also customer advocacy.", "Review and send, Tasks, Sequences"],
  ["Vinay", "SEO and AEO (search and AI answers), site health", "Tasks"],
  ["Vaisakh", "Demand generation, paid, lead capture, inbound follow-up", "Marketing inbound, Sequences, Tasks"],
  ["Avinash", "ABM list and account plays", "Tasks, Sequences"],
  ["Abhinav", "Events", "Events, Tasks"],
  ["Raghav", "Head of marketing: approvals, overdue items, weekly verdicts", "My day, Control panel"],
];

function Table({ heads, rows, grid }: { heads: string[]; rows: string[][]; grid: string }) {
  return (
    <div className="flex flex-col text-sm">
      {rows.map((r) => (
        <div key={r[0]} className={cn("grid gap-x-3 gap-y-0.5 border-b border-line-subtle py-2.5 last:border-0", grid)}>
          {r.map((cell, i) => <div key={heads[i]} className="min-w-0 break-words"><span className="block text-xs text-fg-muted">{heads[i]}</span>{i === 0 ? <span className="font-medium">{cell}</span> : cell}</div>)}
        </div>
      ))}
    </div>
  );
}

/** A read-only explainer. "Needs build" marks a gap between the plan and what the CRM can do today; keep that column current as work ships. */
export function HowItFeedsTab() {
  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader title="The cycle" />
        <CardBody className="grid gap-3 md:grid-cols-5">
          {CYCLE.map(([title, text], i) => (
            <div key={title} className="rounded-md border border-line-subtle p-3"><div className="text-xs text-fg-muted">{i + 1}</div><div className="font-medium">{title}</div><p className="mt-1 text-sm text-fg-muted">{text}</p></div>
          ))}
        </CardBody>
      </Card>
      <Card><CardHeader title="Which page each kind of work runs on" /><CardBody><p className="text-xs text-fg-muted">Anything marked Needs build is a gap between the plan and what the CRM can do today.</p><Table heads={["Kind of work in the plan", "Where the owner does it", "In the CRM today", "What flows back to this panel"]} rows={KINDS} grid="md:grid-cols-4" /></CardBody></Card>
      <Card><CardHeader title="What runs in Beacon Studio and what runs in the CRM" /><CardBody><p className="text-xs text-fg-muted">Anything that reads, researches, judges, drafts or audits runs in Studio. The CRM holds the plan, the records, the queues, the approvals, the schedule and the results.</p><Table heads={["Piece", "Beacon Studio", "CRM"]} rows={SPLIT} grid="md:grid-cols-3" /></CardBody></Card>
      <Card><CardHeader title="Who owns what" /><CardBody><Table heads={["Person", "Owns", "Works from"]} rows={OWNS} grid="md:grid-cols-3" /></CardBody></Card>
    </div>
  );
}
