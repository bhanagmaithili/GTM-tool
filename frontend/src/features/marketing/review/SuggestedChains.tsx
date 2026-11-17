import { useState } from "react";

import { useApplySuggestedChains, usePreviewSuggestedChains } from "@/shared/api/generated/content/content";
import type { SuggestedChain, TeamMember } from "@/shared/api/generated/model";
import { Button, Select, toast } from "@/shared/ui";
import { kindLabel } from "./pieces";

const STATE: Record<SuggestedChain["state"], string> = { create: "Will be filled in", skip: "Already has steps, left as is", blocked: "Pick a person first" };

/** Admins: fill in the approval steps for every kind that has none. Check first; a kind that already has steps is never changed, and nothing is sent. */
export function SuggestedChains({ team, onDone }: { team: TeamMember[] | undefined; onDone: () => void }) {
  const [seo, setSeo] = useState("");
  const [head, setHead] = useState("");
  const [keeper, setKeeper] = useState("");
  const [last, setLast] = useState("");
  const [rows, setRows] = useState<SuggestedChain[] | null>(null);
  const preview = usePreviewSuggestedChains();
  const apply = useApplySuggestedChains();
  const body = { seo: seo || null, head: head || null, keeper: keeper || null, final: last || null };
  const run = async (write: boolean) => {
    try {
      const done = await (write ? apply : preview).mutateAsync({ data: body });
      setRows(done.kinds);
      if (write) {
        toast.success("Steps filled in");
        onDone();
      }
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't work");
    }
  };
  const options = team?.map((person) => (
    <option key={person.id} value={person.id}>
      {person.name}
    </option>
  ));
  const fresh = rows?.some((row) => row.state === "create");
  return (
    <div className="flex flex-col gap-2" aria-label="Suggested chains">
      <p className="text-sm font-medium">Suggested chains</p>
      <p className="text-sm text-fg-muted">Fills in approval steps for every kind that has none, using the roles above and the two people you pick. Kinds that already have steps are never changed.</p>
      <label className="grid grid-cols-1 gap-1 text-sm sm:grid-cols-[minmax(0,10rem)_minmax(0,1fr)] sm:items-center sm:gap-2">
        <span>The SEO reviewer</span>
        <Select aria-label="Person for the SEO check" value={seo} onChange={(event) => setSeo(event.target.value)}>
          <option value="">Nobody picked</option>
          {options}
        </Select>
      </label>
      <label className="grid grid-cols-1 gap-1 text-sm sm:grid-cols-[minmax(0,10rem)_minmax(0,1fr)] sm:items-center sm:gap-2">
        <span>The head of marketing</span>
        <Select aria-label="Person for the head approval" value={head} onChange={(event) => setHead(event.target.value)}>
          <option value="">Nobody picked</option>
          {options}
        </Select>
      </label>
      <label className="grid grid-cols-1 gap-1 text-sm sm:grid-cols-[minmax(0,10rem)_minmax(0,1fr)] sm:items-center sm:gap-2">
        <span>Facts and permissions keeper</span>
        <Select aria-label="Person for the facts and permissions keeper" value={keeper} onChange={(event) => setKeeper(event.target.value)}>
          <option value="">Nobody picked</option>
          {options}
        </Select>
      </label>
      <label className="grid grid-cols-1 gap-1 text-sm sm:grid-cols-[minmax(0,10rem)_minmax(0,1fr)] sm:items-center sm:gap-2">
        <span>Final approver (new facts, permission changes)</span>
        <Select aria-label="Person for the final approval of new facts and permission changes" value={last} onChange={(event) => setLast(event.target.value)}>
          <option value="">Nobody picked</option>
          {options}
        </Select>
      </label>
      <div className="flex flex-wrap gap-2">
        <Button disabled={preview.isPending || apply.isPending} onClick={() => void run(false)}>
          Check what it would do
        </Button>
        <Button variant="primary" disabled={!fresh || apply.isPending} onClick={() => void run(true)}>
          Fill in the empty kinds
        </Button>
      </div>
      {rows && (
        <ul className="flex flex-col gap-1 text-sm" aria-label="What it would do">
          {rows.map((row) => (
            <li key={row.kind} className="min-w-0">
              <span className="font-medium">{kindLabel(row.kind)}</span>: {STATE[row.state]}
              {row.state === "create" && <span className="text-fg-muted"> ({row.steps.map((step) => step.who).join(", then ")})</span>}
              {row.reason && row.state === "blocked" && <span className="text-fg-muted"> {row.reason}</span>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
