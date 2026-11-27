import { ArrowLeft } from "lucide-react";
import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { formatDate } from "@/shared/lib/format";
import { Button, Dialog, EmptyState, Field, Page, PageHeader, Select, Spinner, Tag, Textarea, toast } from "@/shared/ui";
import { NewTopicsBlock } from "./NewTopicsBlock";
import { MIN_IMPRESSIONS, SUGGESTIONS, type ResearchItem, useApprove, useReject, useResearchList, useSaveKeywords, useSuggest } from "./researchApi";
import { LoadFailed } from "../NoAccess";

const STATE_LABEL: Record<string, string> = { none: "No set yet", suggested: "To review", approved: "Approved", rejected: "Rejected" };
const TAG: Record<string, "gray" | "amber" | "green" | "red"> = { none: "gray", suggested: "amber", approved: "green", rejected: "red" };
const stateOf = (item: ResearchItem) => item.research?.state ?? "none";

/** Content > Research: one keyword set per planned slot, from the Search Console queries already stored. Impressions and clicks only (no search volume, difficulty or intent: no tool for them is licensed).
 * The researcher edits and approves it; the owner uses it in Plan. Reads stored rows; nothing is run, posted or sent. */
export function ResearchPage() {
  const navigate = useNavigate();
  const [channel, setChannel] = useState("");
  const [state, setState] = useState("");
  const [params] = useSearchParams();
  const [openId, setOpenId] = useState<string | null>(params.get("slot")); // My day opens a slot's own drawer: /marketing/content/...?slot=<run id>
  const list = useResearchList(channel, state);
  const open = list.data?.items.find((i) => i.run_id === openId) ?? null;

  return (
    <Page>
      <PageHeader
        title="Research"
        description="Two ways to research a slot. For new topics, search the web: the top Google results and competitor pages go to the Research agent, which suggests topics. For pages Beacon already has, pick keywords from the Search Console queries already stored (impressions and clicks only: no search volume, difficulty or intent, because no tool for them is licensed)."
        eyebrow={
          <Button variant="ghost" size="sm" onClick={() => navigate("/marketing")} aria-label="Back">
            <ArrowLeft className="size-4" /> Back
          </Button>
        }
      />
      <div className="flex flex-wrap items-end gap-3 px-4 py-3 md:px-6">
        <Field label="Channel">
          <Select value={channel} onChange={(e) => setChannel(e.target.value)}>
            <option value="">All channels</option>
            {(list.data?.channels ?? []).map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Research">
          <Select value={state} onChange={(e) => setState(e.target.value)}>
            <option value="">Any</option>
            {Object.entries(STATE_LABEL).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <div className="px-4 pb-6 md:px-6">
        {list.isLoading ? (
          <Spinner />
        ) : list.error ? (
          <LoadFailed error={list.error} title="Research didn't load" />
        ) : !list.data?.items.length ? (
          <EmptyState title="No slots to research" description="Slots appear here once a channel is on the new flow and Plan has made them." />
        ) : (
          <table className="w-full text-left text-sm">
            <thead className="text-xs text-fg-muted">
              <tr>
                <th className="py-2 pr-3 font-medium">Publish date</th>
                <th className="py-2 pr-3 font-medium">Channel</th>
                <th className="py-2 pr-3 font-medium">Topic</th>
                <th className="py-2 pr-3 font-medium">Research</th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((item) => (
                <tr key={item.run_id} className="cursor-pointer border-t border-line hover:bg-surface-muted" onClick={() => setOpenId(item.run_id)}>
                  <td className="py-2 pr-3">{item.publish_on ? formatDate(item.publish_on) : "No date"}</td>
                  <td className="py-2 pr-3">{item.channel ?? ""}</td>
                  <td className="py-2 pr-3 text-fg-muted">{item.topic ?? "No topic yet"}</td>
                  <td className="py-2 pr-3">
                    <Tag color={TAG[stateOf(item)]}>{STATE_LABEL[stateOf(item)]}</Tag>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {open ? <SetDrawer key={open.run_id + (open.research?.state ?? "")} item={open} onClose={() => setOpenId(null)} /> : null}
    </Page>
  );
}

function SetDrawer({ item, onClose }: { item: ResearchItem; onClose: () => void }) {
  const [min, setMin] = useState(item.research?.min_impressions ?? 100);
  const [count, setCount] = useState(5);
  const [text, setText] = useState((item.research?.keywords ?? []).map((k) => k.keyword).join("\n"));
  const suggest = useSuggest();
  const save = useSaveKeywords();
  const approve = useApprove();
  const reject = useReject();
  const set = item.research;
  const busy = suggest.isPending || save.isPending || approve.isPending || reject.isPending;

  const run = async (work: () => Promise<unknown>, done: string) => {
    try {
      await work();
      toast.success(done);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't work");
    }
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} side="right" title={`Research: ${item.channel ?? ""}`}>
      <div className="flex flex-col gap-4">
        <p className="text-sm text-fg-muted">
          {item.topic ?? "No topic yet"} {item.publish_on ? `· publishes ${formatDate(item.publish_on)}` : ""}
        </p>
        <NewTopicsBlock runId={item.run_id} topic={item.topic} sources={item.web_sources ?? []} themes={item.research_themes} showRun locked={item.slot_state === "triggered"} />
        <div className="flex flex-wrap items-end gap-3">
          <Field label="Minimum impressions for a query">
            <Select value={min} onChange={(e) => setMin(Number(e.target.value))}>
              {MIN_IMPRESSIONS.map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Suggestions per slot">
            <Select value={count} onChange={(e) => setCount(Number(e.target.value))}>
              {SUGGESTIONS.map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </Select>
          </Field>
          <Button disabled={busy || set?.state === "approved"} onClick={() => run(() => suggest.mutateAsync({ runId: item.run_id, body: { min_impressions: min, suggestions: count } }), "Suggestions made from the stored queries.")}>
            Keywords for existing pages (Search Console)
          </Button>
        </div>
        {set ? (
          <ul className="flex flex-col gap-1 text-sm">
            {set.keywords.map((k) => (
              <li key={k.keyword} className="flex justify-between gap-3 border-b border-line py-1">
                <span>{k.keyword}{k.why ? <span className="block text-xs text-fg-muted">{k.why}</span> : null}</span>
                <span className="text-fg-muted tabular-nums">{k.source === "hand" ? "added by hand" : k.source === "research" ? [k.intent, k.priority && `${k.priority} priority`].filter(Boolean).join(" · ") || "Research agent" : `${k.impressions} impressions · ${k.clicks} clicks`}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-fg-muted">No keyword set yet. Suggest one, or type your own below.</p>
        )}
        <Field label="Keywords, one per line" hint="Saving changes puts an approved set back to review.">
          <Textarea rows={6} value={text} onChange={(e) => setText(e.target.value)} />
        </Field>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" disabled={busy || !text.trim()} onClick={() => run(() => save.mutateAsync({ runId: item.run_id, body: { keywords: text.split("\n").map((k) => k.trim()).filter(Boolean).map((keyword) => ({ keyword })) } }), "Keyword set saved.")}>
            Save keywords
          </Button>
          <Button disabled={busy || set?.state !== "suggested"} onClick={() => run(() => approve.mutateAsync({ runId: item.run_id, body: null }), "Approved. The owner can use it in Plan.")}>
            Approve
          </Button>
          <Button variant="secondary" disabled={busy || !set || set.state === "rejected"} onClick={() => run(() => reject.mutateAsync({ runId: item.run_id, body: null }), "Rejected.")}>
            Reject
          </Button>
          {set?.state === "approved" ? <span className="text-sm text-fg-muted">Approved{set.approved_by_name ? ` by ${set.approved_by_name}` : ""}</span> : null}
        </div>
      </div>
    </Dialog>
  );
}
export default ResearchPage;
