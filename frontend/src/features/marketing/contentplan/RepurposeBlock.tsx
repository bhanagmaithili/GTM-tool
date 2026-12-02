import { useState } from "react";

import { Select, Tag } from "@/shared/ui";
import { type SlotBrief, type SlotItem } from "./planApi";
import { COMPANY_ANGLES, KIND, PERSON_ANGLES, isFounderChannel, repurposed } from "./repurpose";
import { PersonTopics } from "./PersonTopics";
import { isLinkedIn } from "./planFilters";
import { usePublished } from "./researchToolsApi";

/** For a LinkedIn slot: what was published in the last two weeks, each with one button per angle (and, on a founder or leader post, the person it is for). A click fills the brief; it never runs, drafts, spends or sends anything. */
export function RepurposeBlock({ item, brief, onFill }: { item: SlotItem; brief: SlotBrief; onFill: (patch: Partial<SlotBrief>) => void }) {
  const open = isLinkedIn(item.channel) && !item.project && item.slot_state !== "triggered";
  const list = usePublished(open);
  const [personId, setPersonId] = useState("");
  if (!open) return null;
  const founder = isFounderChannel(item.channel);
  const person = founder ? list.data?.people.find((p) => p.id === personId) ?? null : null;
  const angles = founder ? PERSON_ANGLES : COMPANY_ANGLES;
  const items = list.data?.items ?? [];
  return (
    <section aria-label="Repurpose this week's content" className="flex flex-col gap-2 rounded-md border border-line-subtle bg-surface-overlay p-3">
      <h3 className="text-sm font-semibold">Repurpose what we published</h3>
      <p className="text-xs text-fg-muted">Blogs, case studies and pages from the last {list.data?.window_days ?? 14} days. Pick an angle and the brief below is filled (topic, angle, source, proof points); check it, then save. Nothing is drafted or sent.</p>
      {founder ? (
        <label className="flex flex-col gap-1 text-xs font-medium">
          Who is this post for?
          <Select value={personId} onChange={(e) => setPersonId(e.target.value)}>
            <option value="">Nobody chosen</option>
            {(list.data?.people ?? []).map((p) => (
              <option key={p.id} value={p.id}>{p.name}{p.topics.length ? "" : " (no topics recorded)"}</option>
            ))}
          </Select>
        </label>
      ) : null}
      {person ? <PersonTopics key={person.id} person={person} /> : null}
      {list.isLoading ? <p className="text-xs text-fg-muted">Looking…</p> : null}
      {list.isError ? <p role="alert" className="text-xs text-danger">The published list could not be loaded. Try again.</p> : null}
      {list.data && !items.length ? <p className="text-xs text-fg-muted">Nothing with a web address was published in the last {list.data.window_days} days.</p> : null}
      <ul className="flex flex-col gap-2" aria-label="Published pieces">
        {items.map((p) => (
          <li key={p.piece_id} className="flex flex-col gap-1 border-t border-line-subtle pt-2 first:border-t-0 first:pt-0">
            <div className="flex flex-wrap items-baseline gap-2 text-sm">
              <Tag color="gray">{KIND[p.kind] ?? p.kind}</Tag>
              <a href={p.url} target="_blank" rel="noreferrer" className="font-medium underline">{p.title}</a>
              <span className="text-xs text-fg-muted">{p.published_on}</span>
            </div>
            <div className="flex flex-wrap gap-1">
              {angles.map((a) => (
                <button key={a[0]} type="button" className="rounded-full border border-line px-2 py-0.5 text-xs hover:bg-surface-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" aria-label={`${a[0]}: ${p.title}`} onClick={() => onFill(repurposed(brief, p, a, person))}>{a[0]}</button>
              ))}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
