import { useEffect, useState } from "react";

import { Button, Select, Textarea, toast } from "@/shared/ui";
import { formatDay } from "@/shared/lib/format";
import { useAddItem, useSaveNotes, type MarketingReviewAnswer, type Tab, type Which } from "./api";

/** The Review notes box (kept for the period) and the action items: with an owner an item becomes their task and one bell; without, it waits and nothing is sent. */
export function ReviewNotes({ review, tab, which }: { review: MarketingReviewAnswer; tab: Tab; which: Which }) {
  const [notes, setNotes] = useState(review.notes);
  const [text, setText] = useState("");
  const [owner, setOwner] = useState("");
  const [channel, setChannel] = useState("");
  const save = useSaveNotes(tab, which);
  const add = useAddItem(tab, which);
  useEffect(() => setNotes(review.notes), [review.notes, review.window_start]);
  const owners = review.owners.flatMap((o) => (o.owner ? [o.owner] : []));
  const channels = review.owners.flatMap((o) => o.channels.map((c) => c.name));

  return (
    <section aria-label="Review notes" className="rounded-lg border border-line p-4">
      <h2 className="mb-2 text-sm font-semibold text-fg">Review notes</h2>
      <Textarea aria-label="Review notes" rows={4} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="What was said in this review" />
      <div className="mt-2 flex justify-end">
        <Button size="sm" disabled={save.isPending || notes === review.notes} onClick={() => save.mutate(notes, { onSuccess: () => toast.success("Notes saved") })}>
          Save notes
        </Button>
      </div>
      <h3 className="mb-1 mt-3 text-sm font-semibold text-fg">Action items</h3>
      {review.items.length ? (
        <ul className="mb-2 list-disc pl-5 text-sm">
          {review.items.map((i) => (
            <li key={i.id}>
              {i.text}{" "}
              <span className="text-xs text-fg-muted">
                {i.channel ? `${i.channel} · ` : ""}
                {i.owner_name ? `${i.owner_name}${i.has_task ? ", on their list" : ""}` : "no owner yet"}
                {i.due_on ? ` · due ${formatDay(i.due_on)}` : ""}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (!text.trim()) return;
          add.mutate({ text, channel: channel || null, owner_user_id: owner || null }, { onSuccess: () => { setText(""); toast.success(owner ? "Task made and owner told" : "Saved, no owner yet"); } });
        }}
      >
        <Textarea aria-label="Action item" rows={1} className="min-w-[14rem] flex-1" value={text} onChange={(e) => setText(e.target.value)} placeholder="An action for a channel owner" />
        <Select aria-label="Channel" value={channel} onChange={(e) => setChannel(e.target.value)}>
          <option value="">Any channel</option>
          {channels.map((c) => <option key={c} value={c}>{c}</option>)}
        </Select>
        <Select aria-label="Owner" value={owner} onChange={(e) => setOwner(e.target.value)}>
          <option value="">No owner yet</option>
          {owners.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </Select>
        <Button type="submit" size="sm" disabled={add.isPending || !text.trim()}>Add action</Button>
      </form>
    </section>
  );
}
