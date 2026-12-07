import { useEffect, useState } from "react";

import { ApiError } from "@/shared/api/http";
import { Button, Card, ErrorState, Field, Input, Skeleton, Textarea, toast } from "@/shared/ui";
import { type Rules, useResetRules, useRoles, useRules, useSaveRoles, useSaveRules } from "./leadScoringApi";

const ACTIVITY: Record<string, string> = {
  demo_request: "Demo request", contact_sales: "Contact sales form", content_download: "Report or ebook download", event: "Event or workshop", partnership: "Partnership form", other: "Other form",
  unsubscribe: "Unsubscribed", personal_email: "Personal email address", email_open: "Opened an email", email_click: "Clicked an email link", email_reply: "Replied to an email", meeting_request: "Asked for a meeting",
  not_interested: "Replied: not interested", page_visit: "Visited the website (once a day)", pricing_page: "Visited the pricing page", case_study_page: "Read a case study",
};
const num = (v: string) => (v.trim() === "" || Number.isNaN(Number(v)) ? 0 : Number(v));
const lines = (words: string[]) => words.join("\n");
const unlines = (text: string) => text.split("\n").map((w) => w.trim()).filter(Boolean);

function NumberBox({ label, value, onChange }: { label: string; value: number; onChange: (n: number) => void }) {
  return (
    <Field label={label}>
      <Input type="number" value={value} onChange={(e) => onChange(num(e.target.value))} />
    </Field>
  );
}

function Rows({ title, hint, rows, left, right, onChange }: { title: string; hint: string; rows: number[][]; left: string; right: string; onChange: (rows: number[][]) => void }) {
  const set = (i: number, j: number, n: number) => onChange(rows.map((r, k) => (k === i ? r.map((x, m) => (m === j ? n : x)) : r)));
  return (
    <section aria-label={title} className="flex flex-col gap-2">
      <h3 className="text-sm font-semibold">{title}</h3>
      <p className="text-xs text-fg-muted">{hint}</p>
      {rows.map((r, i) => (
        <div key={i} className="flex flex-wrap items-end gap-2">
          <NumberBox label={`${title}: ${left}, row ${i + 1}`} value={r[0]} onChange={(n) => set(i, 0, n)} />
          <NumberBox label={`${title}: ${right}, row ${i + 1}`} value={r[1]} onChange={(n) => set(i, 1, n)} />
          <Button size="sm" variant="secondary" onClick={() => onChange(rows.filter((_, k) => k !== i))} aria-label={`Remove row ${i + 1} of ${title}`}>Remove</Button>
        </div>
      ))}
      <Button size="sm" variant="secondary" className="self-start" onClick={() => onChange([...rows, [0, 0]])}>Add a row</Button>
    </section>
  );
}

function Words({ label, hint, words, onChange }: { label: string; hint?: string; words: string[]; onChange: (w: string[]) => void }) {
  const [text, setText] = useState(lines(words));
  useEffect(() => setText(lines(words)), [words.join("\n")]); // eslint-disable-line react-hooks/exhaustive-deps -- follow a saved or reset list, not every keystroke
  return (
    <Field label={label} hint={hint ?? "One per line."}>
      <Textarea rows={4} value={text} onChange={(e) => { setText(e.target.value); onChange(unlines(e.target.value)); }} />
    </Field>
  );
}

const DUTY_ORDER = ["not_a_fit", "push", "push_events", "send", "budget_change", "replies_mass", "replies_abm"];

/** Who may decide what: the people named for each duty. Marketing admins are always allowed; an empty list means admins only. */
function RolesCard() {
  const roles = useRoles(true);
  const save = useSaveRoles();
  if (!roles.data) return null;
  const { duties, people, users } = roles.data;
  const nameOf = (id: string) => users.find((u) => u.id === id)?.name ?? "Someone";
  const set = (duty: string, ids: string[]) => save.mutate({ ...people, [duty]: ids }, { onError: (e) => toast.error(e instanceof ApiError ? e.detail ?? e.message : "Not saved.") });
  return (
    <Card className="flex flex-col gap-4 p-4">
      <h2 className="text-base font-semibold">Who decides</h2>
      <p className="text-xs text-fg-muted">Marketing admins can always do all of these. Name the others here. Everyone in Marketing can read Lead scoring.</p>
      {DUTY_ORDER.filter((d) => duties[d]).map((duty) => (
        <div key={duty} className="flex flex-col gap-1">
          <span className="text-sm font-medium">{duties[duty]}</span>
          <div className="flex flex-wrap items-center gap-2">
            {(people[duty] ?? []).map((id) => (
              <span key={id} className="inline-flex items-center gap-1 rounded-full border border-line px-2 py-0.5 text-xs">{nameOf(id)}<button type="button" aria-label={`Remove ${nameOf(id)} from: ${duties[duty]}`} className="text-fg-muted hover:text-fg" onClick={() => set(duty, (people[duty] ?? []).filter((x) => x !== id))}>×</button></span>
            ))}
            <select aria-label={`Add a person: ${duties[duty]}`} className="rounded-md border border-line bg-surface px-2 py-1 text-xs" value="" onChange={(e) => e.target.value && set(duty, [...(people[duty] ?? []), e.target.value])}>
              <option value="">Add a person…</option>
              {users.filter((u) => !(people[duty] ?? []).includes(u.id)).map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
            </select>
          </div>
        </div>
      ))}
    </Card>
  );
}

/** Lead scoring > Rules: every number and word list the scoring uses, in plain fields. Saving checks each rule (one that can't be used refuses the whole save) and changes nothing on its own: people are scored again by Score leads now or the nightly pass. */
export function RulesEditor() {
  const view = useRules();
  const save = useSaveRules();
  const reset = useResetRules();
  const [draft, setDraft] = useState<Rules | null>(null);
  useEffect(() => { if (view.data) setDraft(view.data.rules); }, [view.data]);
  if (view.error) return <ErrorState title="The scoring rules could not be loaded" />;
  if (!view.data || !draft) return <Skeleton className="h-48" />;
  const base = view.data.rules;
  const changed = Object.keys(draft).filter((k) => JSON.stringify(draft[k]) !== JSON.stringify(base[k]));
  const set = (key: string, value: unknown) => setDraft({ ...draft, [key]: value });
  const nest = (key: string, field: string, value: unknown) => set(key, { ...draft[key], [field]: value });
  const fail = (e: unknown) => toast.error(e instanceof ApiError ? e.detail ?? e.message : "The rules were not saved.");
  const go = () => save.mutate(Object.fromEntries(changed.map((k) => [k, draft[k]])), { onSuccess: () => toast.success("Rules saved. Press Score leads now to apply them."), onError: fail });
  const tiers = draft.title_tiers as Record<string, { points: number; words: string[] }>;
  return (
    <div className="flex flex-col gap-4">
      <Card className="flex flex-col gap-4 p-4">
        <h2 className="text-base font-semibold">Bands</h2>
        <div className="flex flex-wrap gap-3">
          <NumberBox label="Hot: profile at least" value={draft.hot.profile} onChange={(n) => nest("hot", "profile", n)} />
          <NumberBox label="Hot: activity at least" value={draft.hot.activity} onChange={(n) => nest("hot", "activity", n)} />
          <NumberBox label="Ready for SDR: profile at least" value={draft.ready.profile} onChange={(n) => nest("ready", "profile", n)} />
          <NumberBox label="Ready for SDR: activity at least" value={draft.ready.activity} onChange={(n) => nest("ready", "activity", n)} />
          <NumberBox label="Ready for SDR: combined at least" value={draft.ready.combined} onChange={(n) => nest("ready", "combined", n)} />
          <NumberBox label="Nurture: profile at least" value={draft.nurture_profile} onChange={(n) => set("nurture_profile", n)} />
        </div>
      </Card>
      <Card className="flex flex-col gap-4 p-4">
        <h2 className="text-base font-semibold">Activity points</h2>
        <div className="flex flex-wrap gap-3">
          {Object.keys(draft.activity).map((k) => <NumberBox key={k} label={ACTIVITY[k] ?? k} value={draft.activity[k]} onChange={(n) => nest("activity", k, n)} />)}
        </div>
        <div className="flex flex-wrap gap-3">
          <NumberBox label="Most activity points a person can earn" value={draft.activity_cap} onChange={(n) => set("activity_cap", n)} />
          <NumberBox label="Lowest activity score" value={draft.activity_floor} onChange={(n) => set("activity_floor", n)} />
          <NumberBox label="Most profile points" value={draft.profile_max} onChange={(n) => set("profile_max", n)} />
        </div>
        <Rows title="Points fade" hint="Up to this many days old, this share of the points is kept. Older than the last row is 0. Deductions never fade." rows={draft.decay} left="days" right="% kept" onChange={(r) => set("decay", r)} />
      </Card>
      <Card className="flex flex-col gap-4 p-4">
        <h2 className="text-base font-semibold">Fit (profile)</h2>
        <Rows title="Company size" hint="At least this many employees earns these points." rows={draft.employees} left="employees" right="points" onChange={(r) => set("employees", r)} />
        <Rows title="Company revenue" hint="At least this revenue in US dollars earns these points." rows={draft.revenue_usd} left="revenue" right="points" onChange={(r) => set("revenue_usd", r)} />
        <div className="flex flex-wrap gap-3">
          <NumberBox label="Core industry points" value={draft.industry_points.core} onChange={(n) => nest("industry_points", "core", n)} />
          <NumberBox label="Adjacent industry points" value={draft.industry_points.adjacent} onChange={(n) => nest("industry_points", "adjacent", n)} />
        </div>
        <Words label="Core industries" words={draft.industry_core} onChange={(w) => set("industry_core", w)} />
        <Words label="Adjacent industries" words={draft.industry_adjacent} onChange={(w) => set("industry_adjacent", w)} />
        {(["p0", "p1", "p2"] as const).map((t) => (
          <div key={t} className="flex flex-col gap-2">
            <NumberBox label={`Job title ${t.toUpperCase()} points`} value={tiers[t].points} onChange={(n) => set("title_tiers", { ...tiers, [t]: { ...tiers[t], points: n } })} />
            <Words label={`Job title ${t.toUpperCase()} words`} words={tiers[t].words} onChange={(w) => set("title_tiers", { ...tiers, [t]: { ...tiers[t], words: w } })} />
          </div>
        ))}
      </Card>
      <Card className="flex flex-col gap-4 p-4">
        <h2 className="text-base font-semibold">Not a fit</h2>
        <Words label="Job title words that mean Not a fit" words={draft.not_a_fit_words} onChange={(w) => set("not_a_fit_words", w)} />
        <Words label="Personal email domains (cost points)" words={draft.personal_domains} onChange={(w) => set("personal_domains", w)} />
      </Card>
      {view.data.can_edit ? <RolesCard /> : null}
      {!view.data.can_edit ? <p className="text-sm text-fg-muted">You can read the rules. Raghav changes them.</p> : <div className="flex flex-wrap items-center gap-2">
        <Button disabled={!changed.length} loading={save.isPending} onClick={go}>Save rules</Button>
        <Button variant="secondary" disabled={!changed.length} onClick={() => setDraft(base)}>Undo my edits</Button>
        <Button variant="secondary" loading={reset.isPending} onClick={() => reset.mutate(undefined, { onSuccess: () => toast.success("Back to the starting numbers."), onError: fail })}>Back to the starting numbers</Button>
        <span className="text-xs text-fg-muted">{changed.length ? `${changed.length} changed, not saved yet.` : view.data.saved_by ? `Last saved by ${view.data.saved_by}${view.data.saved_at ? ` on ${view.data.saved_at.slice(0, 10)}` : ""}.` : "Using the starting numbers of the scoring document."}</span>
      </div>}
    </div>
  );
}
