import { ArrowLeft, Plus } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { useCan } from "@/shared/session/me";

import { formatDate } from "@/shared/lib/format";
import { Button, Dialog, EmptyState, Field, Input, Page, PageHeader, Select, Spinner, Tag, Textarea, toast } from "@/shared/ui";
import { type SlotBrief, type SlotItem, useMoveDate, useCreateSlots, useRunNow, useSaveBrief, useWriteMyself, useSlotOptions, useSlots } from "./planApi";
import { LoadFailed } from "../NoAccess";
import { AddPieceDialog, MissingList, ProjectStepButton, RiskTag, SlotActions } from "./PlanParts";
import { AngleHint, KeywordList } from "./BriefResearch";
import { CaseStudyInputs } from "./CaseStudyInputs";
import { GetIdeasBlock } from "./GetIdeasBlock";
import { InProgressElsewhere, SlotWho } from "./InProgress";
import { NewTopicsBlock } from "./NewTopicsBlock";
import { ResearchBlock } from "./ResearchBlock";
import { TrendingBlock } from "./TrendingBlock";
import { CompetitorFields } from "./CompetitorFields";
import { ProofText } from "./ProofText";
import { QuestionsBlock } from "./QuestionsBlock";
import { RepurposeBlock } from "./RepurposeBlock";
import { TrendsBlock } from "./TrendsBlock";
import { TsiaBlock } from "./TsiaBlock";
import { WhoShowsUpBlock } from "./WhoShowsUpBlock";
import { createdLines, isCaseStudy, matches, ownersOf, weekLabel, weeksOf } from "./planFilters";

const EMPTY: SlotBrief = { topic: null, keyword_source: null, hand_keywords: [], reader: null, angle: null, cta: "Book a demo", proof_points: [], proof_text: [], notes: null };

/** Content > Plan: what gets written, and the brief that tells the agent what to write. To plan (the brief is not complete) and In queue (planned, waiting for its day). No review, approval or publish buttons.
 * Saving a brief starts nothing: a slot starts on its day through the existing runner, whose switch and pay gate still decide. */
export function PlanPage() {
  const navigate = useNavigate();
  const [channel, setChannel] = useState("");
  const [week, setWeek] = useState("");
  const [owner, setOwner] = useState("");
  const [adding, setAdding] = useState(false);
  const admin = useCan("marketing_admin");
  const create = useCreateSlots();
  const runNow = useRunNow();
  const write = useWriteMyself();
  const [running, setRunning] = useState<string | null>(null);
  const act = (start: (id: string) => Promise<string>) => async (id: string) => {
    setRunning(id);
    try {
      setMade([await start(id)]);
    } catch (error) {
      const said = error instanceof Error && error.message ? error.message : "That didn't work"; setMade([said]);
      toast.error(said); // never silent: the refusal words show where the person is looking, not only at the top of the page
    } finally {
      setRunning(null);
    }
  };
  const run = act(async (id) => (await runNow.mutateAsync(id)).message);
  const writeIt = act(async (id) => { await write.mutateAsync(id); return "Started. Its empty draft is in Pieces, for you to write."; });
  const [made, setMade] = useState<string[]>([]);
  const createNow = async () => {
    try {
      setMade(createdLines(await create.mutateAsync()));
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't work");
    }
  };
  const [params] = useSearchParams();
  const [openId, setOpenId] = useState<string | null>(params.get("slot")); // My day opens a slot's own drawer: /marketing/content/...?slot=<run id>
  const list = useSlots(channel);
  const all = [...(list.data?.to_plan ?? []), ...(list.data?.in_queue ?? []), ...(list.data?.started ?? [])];
  const open = all.find((i) => i.run_id === openId) ?? null;
  const shown = (items: SlotItem[]) => items.filter((i) => matches(i, week, owner));
  const owners = ownersOf(all);

  return (
    <Page>
      <PageHeader
        title="Plan"
        description="Slots come from each channel's output goal. Write the brief for each one: the agent writes the draft from it. A slot starts the moment its brief is complete and its keyword set is approved."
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
        <Field label="Week">
          <Select value={week} onChange={(e) => setWeek(e.target.value)}>
            <option value="">All weeks</option>
            {weeksOf(all).map((w) => (
              <option key={w} value={w}>
                {weekLabel(w)}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Owner">
          <Select value={owner} onChange={(e) => setOwner(e.target.value)}>
            <option value="">All owners</option>
            {owners.map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </Select>
        </Field>
        <div className="ml-auto flex flex-wrap gap-2">
          {admin ? (
            <Button variant="secondary" disabled={create.isPending} onClick={createNow}>
              Create slots now
            </Button>
          ) : null}
          <Button variant="secondary" onClick={() => setAdding(true)}>
            <Plus className="size-4" /> Add an unplanned piece
          </Button>
        </div>
      </div>
      <div className="flex flex-col gap-8 px-4 pb-6 md:px-6">
        {list.isLoading ? (
          <Spinner />
        ) : list.error ? (
          <LoadFailed error={list.error} title="Plan didn't load" />
        ) : (
          <>
            {made.length ? (
              <div className="flex flex-col gap-1">
                {made.map((n) => (
                  <p key={n} role="status" aria-live="polite" className="text-sm font-medium">
                    {n}
                  </p>
                ))}
              </div>
            ) : null}
            {(list.data?.notes ?? []).map((n) => (
              <p key={n} role="status" className="text-sm text-muted-foreground">
                {n}
              </p>
            ))}
            <SlotTable title="To plan" empty="Nothing to plan. Slots appear here once a channel is on the new flow and has an output goal." items={shown(list.data?.to_plan ?? [])} onOpen={setOpenId} showMissing onRun={run} onWrite={writeIt} running={running} />
            <SlotTable title="In queue" empty="Nothing in the queue yet. A slot goes in the queue when its brief is complete." items={shown(list.data?.in_queue ?? [])} onOpen={setOpenId} onRun={run} onWrite={writeIt} running={running} />
            <SlotTable title="Started" empty="Nothing has started yet. A slot starts the moment its brief is complete and its keyword set is approved." items={shown(list.data?.started ?? [])} onOpen={setOpenId} showState onRun={run} onWrite={writeIt} running={running} />
            <InProgressElsewhere items={list.data?.elsewhere ?? []} />
          </>
        )}
      </div>
      {adding ? <AddPieceDialog channels={list.data?.addable ?? []} defaultChannel={(list.data?.addable ?? []).includes(channel) ? channel : ""} onClose={() => setAdding(false)} /> : null}
      {open ? <BriefDrawer key={open.run_id + open.slot_state + (open.publish_on ?? "")} item={open} onClose={() => setOpenId(null)} /> : null}
    </Page>
  );
}

const LANE: Record<string, { label: string; color: "blue" | "amber" | "green" | "gray" }> = { running: { label: "Running", color: "blue" }, drafting: { label: "Drafting", color: "blue" }, packaging: { label: "Packaging", color: "blue" }, needs_attention: { label: "Needs attention", color: "amber" }, done: { label: "Done", color: "green" } };

function SlotTable({ title, empty, items, onOpen, showMissing, showState, onRun, onWrite, running }: { title: string; empty: string; items: SlotItem[]; onOpen: (id: string) => void; showMissing?: boolean; showState?: boolean; onRun?: (id: string) => void; onWrite?: (id: string) => void; running?: string | null }) {
  return (
    <section aria-label={title}>
      <h2 className="mb-2 text-sm font-semibold">
        {title} <span className="font-normal text-fg-muted">({items.length})</span>
      </h2>
      {!items.length ? (
        <EmptyState title={empty} />
      ) : (
        <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="text-xs text-fg-muted">
            <tr>
              <th className="py-2 pr-3 font-medium">Publish date</th>
              <th className="py-2 pr-3 font-medium">Channel</th>
              <th className="py-2 pr-3 font-medium">Topic</th>
              <th className="py-2 pr-3 font-medium">{showState ? "State" : showMissing ? "Still needed" : "Starts"}</th>
              {(onRun || onWrite) && !showState ? <th className="py-2 pr-3 font-medium"><span className="sr-only">Actions</span></th> : null}
            </tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.run_id} className="cursor-pointer border-t border-line hover:bg-surface-muted" onClick={() => onOpen(item.run_id)}>
                <td className="py-2 pr-3">{item.publish_on ? formatDate(item.publish_on) : "No date"}<RiskTag item={item} /></td>
                <td className="py-2 pr-3">{item.channel ?? ""}</td>
                <td className="py-2 pr-3 text-fg-muted">{item.brief.topic || "No topic yet"}</td>
                <td className="py-2 pr-3">{showState ? <span><Tag color={LANE[item.lane ?? "running"]?.color ?? "gray"}>{LANE[item.lane ?? "running"]?.label ?? "Started"}</Tag>{item.piece_id && item.piece_title ? <Link className="mt-1 block max-w-[14rem] text-xs underline" onClick={(e) => e.stopPropagation()} to={`/marketing/pieces/${item.piece_id}`}>{item.piece_title}{item.piece_status ? ` (${item.piece_status})` : ""}</Link> : null}<SlotWho item={item} />{item.project && item.step_text ? <span className="mt-1 block max-w-[11rem] break-words text-xs text-fg-muted">{item.step_text}</span> : item.note ? <span className="mt-1 block max-w-[10rem] text-xs text-fg-muted">{item.note.replace(/^Needs attention:\s*/, "")}</span> : null}{onRun ? <span className="mt-2 block"><SlotActions item={item} onRun={onRun} busy={running} /></span> : null}<ProjectStepButton item={item} /></span> : showMissing ? <MissingList item={item} /> : formatDate(item.starts_on)}</td>
                {(onRun || onWrite) && !showState ? <td className="py-2 pr-3"><SlotActions item={item} onRun={onRun} onWrite={onWrite} busy={running} /></td> : null}
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      )}
    </section>
  );
}

function BriefDrawer({ item, onClose }: { item: SlotItem; onClose: () => void }) {
  const options = useSlotOptions();
  const save = useSaveBrief();
  const move = useMoveDate();
  const [brief, setBrief] = useState<SlotBrief>({ ...EMPTY, ...item.brief });
  const [date, setDate] = useState(item.publish_on ?? "");
  const [hand, setHand] = useState(item.brief.hand_keywords.join("\n"));
  const set = (patch: Partial<SlotBrief>) => setBrief((b) => ({ ...b, ...patch }));
  const approved = item.research_state === "approved";
  const busy = save.isPending || move.isPending;

  const run = async (work: () => Promise<unknown>, done: string) => {
    try {
      await work();
      toast.success(done);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't work");
    }
  };
  const toggle = (point: string) => set({ proof_points: brief.proof_points.includes(point) ? brief.proof_points.filter((p) => p !== point) : [...brief.proof_points, point] });
  const body = (): SlotBrief => ({ ...brief, hand_keywords: brief.keyword_source === "hand" ? hand.split("\n").map((k) => k.trim()).filter(Boolean) : [] });
  const choices = (values: string[] | undefined, value: string | null, pick: (v: string | null) => void, label: string) => (
    <Field label={label}>
      <Select value={value ?? ""} onChange={(e) => pick(e.target.value || null)}>
        <option value="">Choose…</option>
        {(values ?? []).map((v) => (
          <option key={v} value={v}>
            {v}
          </option>
        ))}
      </Select>
    </Field>
  );

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} side="right" title={`Brief: ${item.channel ?? ""}`}>
      <div className="flex flex-col gap-4">
        <div className="text-sm text-fg-muted">
          <p>Channel: {item.channel ?? ""}</p>
          <p>
            Publish date: {item.publish_on ? formatDate(item.publish_on) : "none"}
            {item.planned_on && item.planned_on !== item.publish_on ? ` (planned for ${formatDate(item.planned_on)})` : ""} · starts {formatDate(item.starts_on)}
          </p>
        </div>
        {item.slot_state === "triggered" ? null : <p className="text-xs text-fg-muted">Fill in the topic, keywords, reader and angle, then save. The slot moves to In queue and its draft starts on the start date. Nothing is advanced by hand.</p>}
        <div className="flex flex-wrap items-end gap-2">
          <Field label="Move the publish date" hint={`By up to ${options.data?.max_move_days ?? 5} working days from the planned date.`}>
            <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
          </Field>
          <Button variant="secondary" disabled={busy || !date || date === item.publish_on} onClick={() => run(() => move.mutateAsync({ runId: item.run_id, publishOn: date }), "Publish date moved.")}>
            Move date
          </Button>
        </div>
        <Field label="Topic"><Input value={brief.topic ?? ""} onChange={(e) => set({ topic: e.target.value })} /></Field>
        <GetIdeasBlock item={item} onTopic={(topic) => set({ topic })} />
        <RepurposeBlock item={item} brief={brief} onFill={set} />
        <TrendingBlock channel={item.channel} topic={brief.topic} onTopic={(topic) => set({ topic })} />
        <QuestionsBlock item={item} topic={brief.topic} questions={brief.questions ?? []} onChange={(questions) => set({ questions })} />
        <TrendsBlock item={item} topic={brief.topic} onTopic={(topic) => set({ topic })} />
        <WhoShowsUpBlock item={item} topic={brief.topic} />
        <TsiaBlock item={item} topic={brief.topic} />
        <NewTopicsBlock runId={item.run_id} topic={brief.topic} sources={item.web_sources ?? []} locked={item.project || item.slot_state === "triggered"} />
        <ResearchBlock item={item} onTopic={(topic) => set({ topic })} />
        <Field label="Keyword set" hint={approved ? undefined : "Research has not approved a set for this slot yet."}>
          <Select value={brief.keyword_source ?? ""} onChange={(e) => set({ keyword_source: (e.target.value || null) as SlotBrief["keyword_source"] })}>
            <option value="">Choose…</option>
            <option value="approved_set" disabled={!approved}>
              Approved set for this slot ({item.research_keywords.length} keywords)
            </option>
            <option value="hand">Add keywords by hand</option>
          </Select>
        </Field>
        <KeywordList keywords={item.research_keywords} approved={approved} />
        {brief.keyword_source === "hand" ? (
          <Field label="Keywords, one per line">
            <Textarea rows={4} value={hand} onChange={(e) => setHand(e.target.value)} />
          </Field>
        ) : null}
        {choices(options.data?.readers, brief.reader, (reader) => set({ reader }), "Reader")}
        {choices(options.data?.angles, brief.angle, (angle) => set({ angle }), "Angle")}
        <AngleHint item={item} />
        {choices(options.data?.ctas, brief.cta, (cta) => set({ cta }), "Call to action")}
        <fieldset className="flex flex-col gap-1">
          <legend className="mb-1 text-sm font-medium">Proof points to use</legend>
          {(options.data?.proof_points ?? []).map((point) => (
            <label key={point} className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={brief.proof_points.includes(point)} onChange={() => toggle(point)} />
              {point}
            </label>
          ))}
          <p className="text-xs text-fg-muted">Only approved facts are used.</p>
        </fieldset>
        <ProofText lines={brief.proof_text ?? []} onChange={(proof_text) => set({ proof_text })} />
        {isCaseStudy(item.channel) ? <CaseStudyInputs value={brief.case_study} onChange={(case_study) => set({ case_study })} /> : null}
        {item.needs_competitor ? <CompetitorFields brief={brief} onChange={set} /> : null}
        <Field label="Notes to the agent">
          <Textarea rows={4} value={brief.notes ?? ""} onChange={(e) => set({ notes: e.target.value })} />
        </Field>
        {item.missing.length ? <p className="text-sm text-fg-muted">Still needed: {item.missing.join("; ")}.</p> : <p className="text-sm text-fg-muted">The brief is complete.</p>}
        <div className="flex gap-2">
          <Button disabled={busy} onClick={() => run(() => save.mutateAsync({ runId: item.run_id, body: body() }), "Brief saved.")}>
            Save brief
          </Button>
          <Button variant="secondary" onClick={onClose}>
            Close
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
export default PlanPage;
