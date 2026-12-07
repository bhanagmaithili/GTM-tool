import { ArrowLeft } from "lucide-react";
import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { formatDate } from "@/shared/lib/format";
import { Button, Dialog, EmptyState, Field, Input, Page, PageHeader, Select, Spinner, Tag, Textarea, toast } from "@/shared/ui";
import { GetIdeasBlock } from "./GetIdeasBlock";
import { NewTopicsBlock } from "./NewTopicsBlock";
import { QuestionsBlock } from "./QuestionsBlock";
import { ResearchBlock } from "./ResearchBlock";
import { TrendsBlock } from "./TrendsBlock";
import { TrendingBlock } from "./TrendingBlock";
import { TsiaBlock } from "./TsiaBlock";
import { WhoShowsUpBlock } from "./WhoShowsUpBlock";
import { MIN_IMPRESSIONS, SUGGESTIONS, type ResearchItem, useApprove, useReject, useResearchList, useSaveKeywords, useSaveTopic, useSuggest } from "./researchApi";
import { LoadFailed } from "../NoAccess";
import { ResearchSummary } from "./ResearchSummary";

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
        description="Do all the research for a slot here: pick the topic, see who shows up, choose the questions to answer and the keywords, then approve. The brief in Plan is written from what you approve. Search Console keywords show impressions and clicks only: no search volume, difficulty or intent, because no tool for them is licensed."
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
  const saveTopic = useSaveTopic();
  const [typed, setTyped] = useState("");
  const approve = useApprove();
  const reject = useReject();
  const set = item.research;
  const busy = saveTopic.isPending || suggest.isPending || save.isPending || approve.isPending || reject.isPending;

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
        <p className="text-sm text-fg-muted">{item.publish_on ? `Publishes ${formatDate(item.publish_on)}` : "No publish date"}</p>
        <h3 className="text-sm font-semibold">Step 1. Pick the topic</h3>
        <p className="text-sm">{item.topic ? <>Topic: <strong>{item.topic}</strong></> : <span className="text-fg-muted">No topic yet. Pick one below, or add your own.</span>}</p>
        <GetIdeasBlock item={item} onTopic={(topic) => run(() => saveTopic.mutateAsync({ runId: item.run_id, body: { topic } }), "Topic saved.")} />
        <TrendingBlock channel={item.channel} topic={item.topic} onTopic={(topic) => run(() => saveTopic.mutateAsync({ runId: item.run_id, body: { topic } }), "Topic saved.")} />
        <TrendsBlock item={item} topic={item.topic} onTopic={(topic) => run(() => saveTopic.mutateAsync({ runId: item.run_id, body: { topic } }), "Topic saved.")} />
        <TsiaBlock item={item} topic={item.topic} />
        <WhoShowsUpBlock item={item} topic={item.topic} />
        <NewTopicsBlock runId={item.run_id} topic={item.topic} sources={item.web_sources ?? []} themes={item.research_themes} showRun locked={item.slot_state === "triggered"} onTopic={(topic) => run(() => saveTopic.mutateAsync({ runId: item.run_id, body: { topic } }), "Topic saved.")} />
        <ResearchBlock item={item} onTopic={(topic) => run(() => saveTopic.mutateAsync({ runId: item.run_id, body: { topic } }), "Topic saved.")} />
        <div className="flex flex-wrap items-end gap-2">
          <Field label="Add your own topic">
            <Input value={typed} maxLength={300} onChange={(e) => setTyped(e.target.value)} />
          </Field>
          <Button variant="secondary" disabled={busy || !typed.trim() || item.slot_state === "triggered"} onClick={() => run(async () => { await saveTopic.mutateAsync({ runId: item.run_id, body: { topic: typed.trim() } }); setTyped(""); }, "Topic saved.")}>
            Use this topic
          </Button>
        </div>
        <h3 className="pt-2 text-sm font-semibold">Step 2. Keywords and questions for this topic</h3>
        <p className="text-xs text-fg-muted">Run research (above) for the agent's Primary and Secondary keywords, or use the Search Console button below. Pick from them, add your own, then approve.</p>
        <QuestionsBlock item={item} topic={item.topic} questions={item.questions ?? []} onChange={(questions) => run(() => saveTopic.mutateAsync({ runId: item.run_id, body: { questions } }), "Questions saved.")} />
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
        {set ? null : <p className="text-sm text-fg-muted">No keyword set yet. Suggest one, or type your own below.</p>}
        <Field label="Keywords, one per line" hint="Saving changes puts an approved set back to review.">
          <Textarea rows={6} value={text} onChange={(e) => setText(e.target.value)} />
        </Field>
        <h3 className="pt-2 text-sm font-semibold">Step 3. Review and approve</h3>
        <ResearchSummary topic={item.topic} keywords={set?.keywords ?? []} questions={item.questions ?? []} sources={item.web_sources ?? []} />
        {(item.questions ?? []).length && (item.web_sources ?? []).length ? null : <p role="status" className="text-xs text-fg-muted">Nothing chosen yet for {[!(item.questions ?? []).length && "questions to answer", !(item.web_sources ?? []).length && "who ranks and sources"].filter(Boolean).join(" and ")}. You can still approve; the writer will not have {(item.questions ?? []).length || (item.web_sources ?? []).length ? "that" : "them"}.</p>}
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
