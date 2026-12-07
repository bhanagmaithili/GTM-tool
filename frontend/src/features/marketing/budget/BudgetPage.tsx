import { ArrowLeft, Wallet } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { ApiError } from "@/shared/api/http";
import { Button, Card, Dialog, EmptyState, ErrorState, Field, IconMark, Input, Page, PageHeader, Select, Skeleton, Tag, Textarea, Toolbar, toast } from "@/shared/ui";
import { useMeCan } from "../leadscoring/leadScoringApi";
import { type BudgetRequest, type Overview, type Status, type Tab, useApprove, useCeo, useComment, useCounts, useCreateRequest, useDone, useEditRequest, useOverview, useRequest, useRequests, useResolve, useSendBack, useSetLine, useSetPlan, useSubmit } from "./budgetApi";

const STATUS: Record<Status, string> = { draft: "Draft", to_review: "To review", sent_back: "Sent back", to_ceo: "Waiting for the CEO", asked: "The CEO asked a question", ready_to_do: "Ready to do", rejected: "Rejected", done: "Done" };
const COLOR: Record<Status, "gray" | "amber" | "green" | "red" | "blue"> = { draft: "gray", to_review: "amber", sent_back: "red", to_ceo: "blue", asked: "blue", ready_to_do: "green", rejected: "red", done: "gray" };
const TABS: [Tab | "plan", string][] = [["plan", "Monthly budget"], ["to_review", "To review"], ["sent_back", "Sent back"], ["ready_to_do", "Ready to do"], ["done", "Done"]];
const money = (v: string | number) => Number(v).toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
const monthName = (m: string) => new Date(`${m}-01T00:00:00`).toLocaleString("en-US", { month: "short", year: "2-digit" });
const why = (e: unknown) => (e instanceof ApiError ? e.detail ?? e.message : "That did not work. Try again.");

function Planned({ ov }: { ov: Overview }) {
  const line = useSetLine();
  const plan = useSetPlan();
  const [channel, setChannel] = useState("");
  const [month, setMonth] = useState(ov.months[0]);
  const [amount, setAmount] = useState("");
  const [year, setYear] = useState(ov.plan?.fiscal_year ?? "");
  const [total, setTotal] = useState(ov.plan?.annual_total ?? "");
  const [start, setStart] = useState(ov.plan?.start_month ?? 4);
  return (
    <div className="flex flex-col gap-4">
      <Card className="flex flex-col gap-2 p-4">
        <div className="flex flex-wrap items-baseline gap-3">
          <h2 className="text-base font-semibold">{ov.plan ? `${ov.plan.fiscal_year} budget` : "Monthly budget"}</h2>
          <span className="text-sm">{money(ov.year_total)} planned{ov.plan ? ` of ${money(ov.plan.annual_total)} for the year` : ""}</span>
          {ov.over_plan ? <Tag color="red">Over the annual plan</Tag> : null}
          {!ov.plan ? <span className="text-xs text-fg-muted">No annual plan set yet.</span> : null}
        </div>
        {!ov.channels.length ? <EmptyState title="No budget yet" description="A marketing admin sets each channel's monthly budget below." /> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="text-left text-xs text-fg-muted"><th className="py-2 pr-3">Channel</th>{ov.months.map((m) => <th key={m} className="px-2 text-right">{monthName(m)}</th>)}</tr></thead>
              <tbody>
                {ov.channels.map((c) => (
                  <tr key={c} className="border-t border-line-subtle"><td className="py-1.5 pr-3 font-medium">{c}</td>{ov.months.map((m) => <td key={m} className="px-2 text-right tabular-nums">{ov.lines[c]?.[m] ? money(ov.lines[c][m]) : <span className="text-fg-muted">-</span>}</td>)}</tr>
                ))}
                <tr className="border-t border-line font-semibold"><td className="py-1.5 pr-3">All channels</td>{ov.months.map((m) => <td key={m} className="px-2 text-right tabular-nums">{money(ov.month_totals[m] ?? 0)}</td>)}</tr>
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {ov.can_edit ? (
        <Card className="flex flex-col gap-4 p-4">
          <h2 className="text-base font-semibold">Set the plan (marketing admin)</h2>
          <div className="flex flex-wrap items-end gap-3">
            <Field label="Fiscal year"><Input value={year} placeholder="FY26-27" onChange={(e) => setYear(e.target.value)} /></Field>
            <Field label="Annual budget (USD)"><Input type="number" value={total} onChange={(e) => setTotal(e.target.value)} /></Field>
            <Field label="Year starts in month"><Input type="number" min={1} max={12} value={start} onChange={(e) => setStart(Number(e.target.value))} /></Field>
            <Button variant="secondary" disabled={!year || !total} loading={plan.isPending} onClick={() => plan.mutate({ fiscal_year: year, annual_total: total, start_month: start }, { onSuccess: () => toast.success("Annual plan saved."), onError: (e) => toast.error(why(e)) })}>Save annual plan</Button>
          </div>
          <div className="flex flex-wrap items-end gap-3">
            <Field label="Channel"><Input list="budget-channels" value={channel} onChange={(e) => setChannel(e.target.value)} /></Field>
            <datalist id="budget-channels">{ov.channels.map((c) => <option key={c} value={c} />)}</datalist>
            <Field label="Month"><Select value={month} onChange={(e) => setMonth(e.target.value)}>{ov.months.map((m) => <option key={m} value={m}>{monthName(m)}</option>)}</Select></Field>
            <Field label="Budget (USD)"><Input type="number" value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>
            <Button variant="secondary" disabled={!channel.trim() || amount === ""} loading={line.isPending} onClick={() => line.mutate({ channel, month, amount }, { onSuccess: () => { toast.success("Month saved."); setAmount(""); }, onError: (e) => toast.error(why(e)) })}>Set this month</Button>
          </div>
          <p className="text-xs text-fg-muted">This is the starting plan. A change to a month that is already running is a request, so it has a reviewer and a trail. The CRM never changes a budget in an ad platform.</p>
        </Card>
      ) : null}
    </div>
  );
}

function NewRequest({ ov, onClose, onMade }: { ov: Overview; onClose: () => void; onMade: (id: string) => void }) {
  const create = useCreateRequest();
  const [channel, setChannel] = useState("");
  const [month, setMonth] = useState(ov.months[0]);
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const was = ov.lines[channel.trim()]?.[month];
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="New budget request" description="Saved as a draft. Send it for review when it is ready."
      footer={<><Button variant="secondary" size="sm" onClick={onClose}>Cancel</Button><Button size="sm" disabled={!channel.trim() || amount === "" || !reason.trim()} loading={create.isPending} onClick={() => create.mutate({ id: "", body: { channel, month, to_amount: amount, reason } }, { onSuccess: (r) => onMade(r.id), onError: (e) => toast.error(why(e)) })}>Save draft</Button></>}>
      <div className="flex flex-col gap-3">
        <Field label="Channel"><Input list="request-channels" value={channel} onChange={(e) => setChannel(e.target.value)} /></Field>
        <datalist id="request-channels">{ov.channels.map((c) => <option key={c} value={c} />)}</datalist>
        <Field label="Month"><Select value={month} onChange={(e) => setMonth(e.target.value)}>{ov.months.map((m) => <option key={m} value={m}>{monthName(m)}</option>)}</Select></Field>
        <Field label="New budget (USD)" hint={`It is ${was ? money(was) : "not set"} now.`}><Input type="number" value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>
        <Field label="Why"><Textarea rows={3} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      </div>
    </Dialog>
  );
}

function Detail({ id, ov, onBack }: { id: string; ov: Overview; onBack: () => void }) {
  const found = useRequest(id);
  const r = found.data;
  const canChange = useMeCan().data?.budget_change ?? false;
  const act = { edit: useEditRequest(), submit: useSubmit(), back: useSendBack(), approve: useApprove(), ceo: useCeo(), comment: useComment(), resolve: useResolve(), done: useDone() };
  const [amount, setAmount] = useState<string | null>(null);
  const [reason, setReason] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [figure, setFigure] = useState<string | null>(null);
  const [anyway, setAnyway] = useState(false);
  if (found.error) return <ErrorState title="That request could not be loaded" />;
  if (!r) return <Skeleton className="h-48" />;
  const go = (run: (cb: { onSuccess: () => void; onError: (e: unknown) => void }) => void, ok: string, after?: () => void) => run({ onSuccess: () => { toast.success(ok); setNote(""); after?.(); }, onError: (e) => toast.error(why(e)) });
  const editable = (r.status === "draft" || r.status === "sent_back") && (r.mine || ov.can_edit);
  const reviewing = r.status === "to_review" && ov.can_decide && !r.mine;
  const ceo = (r.status === "to_ceo" || r.status === "asked") && ov.is_ceo;
  return (
    <div className="flex flex-col gap-4">
      <Button size="sm" variant="ghost" className="self-start" onClick={onBack}><ArrowLeft className="size-4" /> Back to the list</Button>
      <Card className="flex flex-col gap-3 p-4">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-base font-semibold">{r.channel}, {monthName(r.month)}</h2>
          <Tag color={COLOR[r.status]}>{STATUS[r.status]}</Tag>
          {r.above_plan ? <Tag color="red">Above the annual plan</Tag> : null}
        </div>
        <p className="text-sm">{money(r.from_amount)} to <strong>{money(r.to_amount)}</strong>{r.done_amount ? `, set to ${money(r.done_amount)} in the ad platform` : ""}</p>
        <p className="text-sm text-fg-muted">Written by {r.created_by ?? "someone"}. {r.reason}</p>
        {editable ? (
          <div className="flex flex-col gap-2 border-t border-line-subtle pt-3">
            <div className="flex flex-wrap items-end gap-3">
              <Field label="New budget (USD)"><Input type="number" value={amount ?? r.to_amount} onChange={(e) => setAmount(e.target.value)} /></Field>
              <Field label="Why"><Input value={reason ?? r.reason} onChange={(e) => setReason(e.target.value)} /></Field>
              <Button variant="secondary" disabled={amount === null && reason === null} onClick={() => go((cb) => act.edit.mutate({ id, body: { ...(amount !== null ? { to_amount: amount } : {}), ...(reason !== null ? { reason } : {}) } }, cb), "Saved.", () => { setAmount(null); setReason(null); })}>Save changes</Button>
              <Button onClick={() => go((cb) => act.submit.mutate({ id, body: null }, cb), "Sent for review.")}>Send for review</Button>
            </div>
          </div>
        ) : null}
        {reviewing ? (
          <div className="flex flex-col gap-2 border-t border-line-subtle pt-3">
            <Field label="A comment (required to send it back)"><Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => act.approve.mutate({ id, body: { anyway: false } }, { onSuccess: () => toast.success("Approved."), onError: (e) => (e instanceof ApiError && /approve anyway/.test(e.detail ?? e.message) ? setAnyway(true) : toast.error(why(e))) })}>Approve</Button>
              <Button variant="secondary" disabled={!note.trim()} onClick={() => go((cb) => act.back.mutate({ id, body: { comment: note } }, cb), "Sent back.")}>Send back</Button>
            </div>
          </div>
        ) : null}
        {ceo ? (
          <div className="flex flex-col gap-2 border-t border-line-subtle pt-3">
            <p className="text-sm text-fg-muted">This is above the annual plan.</p>
            <Field label="A comment (required to reject or ask)"><Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => go((cb) => act.ceo.mutate({ id, body: { action: "approve", comment: note || undefined } }, cb), "Approved.")}>Approve</Button>
              <Button variant="secondary" disabled={!note.trim()} onClick={() => go((cb) => act.ceo.mutate({ id, body: { action: "ask", comment: note } }, cb), "Question sent.")}>Ask a question</Button>
              <Button variant="secondary" disabled={!note.trim()} onClick={() => go((cb) => act.ceo.mutate({ id, body: { action: "reject", comment: note } }, cb), "Rejected.")}>Reject</Button>
            </div>
          </div>
        ) : null}
        {r.status === "ready_to_do" && !canChange ? (
          <p className="border-t border-line-subtle pt-3 text-sm text-fg-muted">Approved. The people named for budget changes change it in the ad platform and mark it done.</p>
        ) : null}
        {r.status === "ready_to_do" && canChange ? (
          <div className="flex flex-col gap-2 border-t border-line-subtle pt-3">
            <p className="text-sm text-fg-muted">Change the budget in the ad platform yourself, then type the figure you set. The CRM does not change it for you.</p>
            <div className="flex flex-wrap items-end gap-3">
              <Field label="The new budget you set (USD)"><Input type="number" value={figure ?? r.to_amount} onChange={(e) => setFigure(e.target.value)} /></Field>
              <Button onClick={() => go((cb) => act.done.mutate({ id, body: { new_amount: figure ?? r.to_amount } }, cb), "Marked done.")}>Mark done</Button>
            </div>
          </div>
        ) : null}
      </Card>
      <Card className="flex flex-col gap-2 p-4">
        <h3 className="text-sm font-semibold">Comments and trail</h3>
        {!r.comments.length ? <p className="text-sm text-fg-muted">Nothing yet.</p> : (
          <ul className="flex flex-col gap-1.5">
            {r.comments.map((c) => (
              <li key={c.id} className="flex flex-wrap items-baseline gap-2 text-sm">
                <span className="font-medium">{c.author ?? "Someone"}</span><Tag color="gray">{c.kind.replace("_", " ")}</Tag><span>{c.body}</span>
                {c.open ? <Button size="sm" variant="secondary" onClick={() => go((cb) => act.resolve.mutate({ id, body: { commentId: c.id } }, cb), "Resolved.")}>Resolve</Button> : null}
              </li>
            ))}
          </ul>
        )}
        <div className="flex flex-wrap items-end gap-2">
          <Field label={r.status === "asked" && r.mine ? "Your answer to the CEO" : "Add a comment"}><Input value={note} onChange={(e) => setNote(e.target.value)} /></Field>
          <Button variant="secondary" disabled={!note.trim()} onClick={() => go((cb) => act.comment.mutate({ id, body: { comment: note } }, cb), "Added.")}>Add</Button>
        </div>
      </Card>
      <Dialog open={anyway} onOpenChange={setAnyway} title="Approve anyway?" description={`${r.open_comments} comment${r.open_comments === 1 ? " is" : "s are"} still open.`}
        footer={<><Button variant="secondary" size="sm" onClick={() => setAnyway(false)}>Not yet</Button><Button size="sm" onClick={() => act.approve.mutate({ id, body: { anyway: true } }, { onSuccess: () => { setAnyway(false); toast.success("Approved."); }, onError: (e) => toast.error(why(e)) })}>Approve anyway</Button></>}>
        <p className="text-sm text-fg-muted">The comments stay on the request.</p>
      </Dialog>
    </div>
  );
}

function List({ tab, onOpen }: { tab: Tab; onOpen: (id: string) => void }) {
  const list = useRequests(tab);
  if (list.error) return <ErrorState title="Requests could not be loaded" />;
  if (!list.data) return <Skeleton className="h-32" />;
  if (!list.data.items.length) return <EmptyState title="Nothing here" description={tab === "to_review" ? "No request is waiting for review." : "No requests in this tab."} />;
  return (
    <Card>
      <table className="w-full text-sm">
        <thead><tr className="text-left text-xs text-fg-muted"><th className="px-4 py-2">Channel</th><th>Month</th><th className="text-right">From</th><th className="text-right">To</th><th>By</th><th className="pr-4">State</th></tr></thead>
        <tbody>
          {list.data.items.map((r: BudgetRequest) => (
            <tr key={r.id} className="border-t border-line-subtle">
              <td className="px-4 py-2"><button type="button" className="text-left font-medium underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" onClick={() => onOpen(r.id)}>{r.channel}</button></td>
              <td>{monthName(r.month)}</td><td className="text-right tabular-nums">{money(r.from_amount)}</td><td className="text-right tabular-nums">{money(r.to_amount)}</td><td>{r.created_by ?? ""}</td>
              <td className="pr-4"><Tag color={COLOR[r.status]}>{STATUS[r.status]}</Tag></td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

/** Marketing > Workflows > Budget and approvals: the monthly budget by channel against the annual plan, and the change requests (To review, Sent back, Ready to do, Done). A writer raises a change, a marketing admin sends it back with a comment or approves it, the CEO decides what goes over the annual plan,
 * and the person who changes the budget by hand in the ad platform marks it done with the new figure. The CRM never changes a platform budget. */
export default function BudgetPage() {
  const ov = useOverview();
  const counts = useCounts().data?.counts;
  const [params] = useSearchParams();  // a bell opens the request itself: ?request=<id>&tab=ready_to_do
  const [tab, setTab] = useState<Tab | "plan">(() => (TABS.find(([key]) => key === params.get("tab"))?.[0] ?? "plan"));
  const [open, setOpen] = useState<string | null>(() => params.get("request"));
  const [adding, setAdding] = useState(false);
  return (
    <Page>
      <PageHeader
        icon={<IconMark><Wallet /></IconMark>}
        eyebrow={<Link to="/marketing" className="inline-flex items-center gap-1 font-medium text-fg hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"><ArrowLeft className="size-3.5" /> Back</Link>}
        title="Budget and approvals"
        description="The monthly budget by channel and the changes waiting for approval. A change is made by hand in the ad platform, then marked done here."
        actions={<Button disabled={!ov.data} onClick={() => setAdding(true)}>New request</Button>}
      />
      <Toolbar>
        {TABS.map(([key, label]) => <Button key={key} size="sm" variant={tab === key ? "primary" : "secondary"} onClick={() => { setTab(key); setOpen(null); }}>{label}{key !== "plan" && counts?.[key] ? ` ${counts[key]}` : ""}</Button>)}
      </Toolbar>
      <div className="flex flex-col gap-4 p-4 md:p-6">
        {ov.error ? <ErrorState title="The budget could not be loaded" /> : !ov.data ? <Skeleton className="h-48" /> : open ? <Detail id={open} ov={ov.data} onBack={() => setOpen(null)} /> : tab === "plan" ? <Planned key={ov.data.plan?.fiscal_year ?? "none"} ov={ov.data} /> : <List tab={tab} onOpen={setOpen} />}
      </div>
      {adding && ov.data ? <NewRequest ov={ov.data} onClose={() => setAdding(false)} onMade={(id) => { setAdding(false); setTab("sent_back"); setOpen(id); }} /> : null}
    </Page>
  );
}
