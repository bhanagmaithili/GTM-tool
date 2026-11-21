import { ArrowLeft, Target } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, Navigate } from "react-router-dom";

import { meCan } from "@/shared/session/can";
import { useMe } from "@/shared/session/me";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Select, Skeleton, Toolbar } from "@/shared/ui";
import { AddGoalForm } from "./AddGoalForm";
import { GoalRow } from "./GoalParts";
import { useGoalOptions, useGoals } from "./goalsApi";

const LEVELS = [
  { value: "motion", label: "Motion goals" },
  { value: "category", label: "Category goals" },
  { value: "channel", label: "Channel goals" },
] as const;

/** Workflows > Goals: every result goal across motions, categories and channels, each one record shared with its channel page. Output goals are not here: they live on the channel. For marketing admins. */
export function GoalsPage() {
  const me = useMe().data;
  const allowed = !me || meCan(me, "marketing_admin"); // the server refuses everyone else too; this only keeps them from a page that cannot load
  const [level, setLevel] = useState("");
  const [applies, setApplies] = useState("");
  const [owner, setOwner] = useState("");
  const [archived, setArchived] = useState(false);
  const [adding, setAdding] = useState(false);
  const options = useGoalOptions({ enabled: allowed }).data;
  const goals = useGoals({ level: level || undefined, owner: owner || undefined, archived }, allowed);
  const all = useMemo(() => goals.data?.items ?? [], [goals.data]);
  const appliesList = useMemo(() => [...new Set(all.map((g) => g.applies_to))].sort(), [all]);
  const rows = all.filter((g) => !applies || g.applies_to === applies);
  if (!allowed) return <Navigate to="/marketing" replace />;

  return (
    <Page>
      <PageHeader
        icon={<IconMark><Target /></IconMark>}
        eyebrow={
          <Link to="/marketing" className="inline-flex items-center gap-1 font-medium text-fg hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
            <ArrowLeft className="size-3.5" /> Back
          </Link>
        }
        title="Goals"
        description="What each motion, category and channel should achieve. A goal is one record, so a change here shows on its channel page and the other way round. A higher-level goal is its own target, not the sum of its channels'. How much a channel makes (pieces per period) is its output goal, set on the channel."
        actions={!adding ? <Button size="sm" onClick={() => setAdding(true)}>Add a goal</Button> : undefined}
      />
      <Toolbar>
        <Select aria-label="Level" value={level} onChange={(e) => { setLevel(e.target.value); setApplies(""); }} className="w-auto">
          <option value="">All levels</option>
          {LEVELS.map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}
        </Select>
        <Select aria-label="Applies to" value={applies} onChange={(e) => setApplies(e.target.value)} className="w-auto">
          <option value="">Everything</option>
          {appliesList.map((a) => <option key={a} value={a}>{a}</option>)}
        </Select>
        <Select aria-label="Owner" value={owner} onChange={(e) => setOwner(e.target.value)} className="w-auto">
          <option value="">Any owner</option>
          {(options?.people ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </Select>
        <Select aria-label="Status" value={archived ? "archived" : "active"} onChange={(e) => setArchived(e.target.value === "archived")} className="w-auto">
          <option value="active">Active goals</option>
          <option value="archived">Archived goals</option>
        </Select>
      </Toolbar>
      <div className="flex flex-col gap-6 px-4 py-5 md:px-6">
        {adding ? <AddGoalForm onDone={() => setAdding(false)} /> : null}
        <p className="text-xs text-fg-muted">
          Progress colours: red below the goal's first threshold, orange below its second, green from there (50 and 75 unless changed). A colour shows once the period's result is read in Analytics, which is not built yet; until then each goal shows its target and the targets it has had.
        </p>
        {goals.isPending ? (
          <Skeleton className="h-48" />
        ) : goals.isError ? (
          <ErrorState title="Couldn't load the goals" />
        ) : rows.length === 0 ? (
          <EmptyState title={archived ? "No archived goals" : "No goals yet"} description={archived ? "Archived goals keep their history and show here." : "Add a goal, or add one from a channel's page."} />
        ) : (
          LEVELS.filter((l) => rows.some((g) => g.level === l.value)).map((l) => (
            <section key={l.value} aria-label={l.label} className="flex flex-col gap-1">
              <h2 className="text-sm font-medium text-fg">{l.label}</h2>
              <ul className="divide-y divide-line-subtle">{rows.filter((g) => g.level === l.value).map((g) => <GoalRow key={g.id} goal={g} canEdit={!archived} showApplies />)}</ul>
            </section>
          ))
        )}
      </div>
    </Page>
  );
}

export default GoalsPage;
