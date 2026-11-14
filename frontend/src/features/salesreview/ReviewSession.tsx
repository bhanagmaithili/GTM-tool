import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import type { ItemView, SessionView } from "@/shared/api/generated/model";
import {
  useAddItem,
  useDecideItem,
  useRememberUsualMeeting,
} from "@/shared/api/generated/sales-review/sales-review";
import { formatDay } from "@/shared/lib/format";
import { Badge, Button, EmptyState, Select } from "@/shared/ui";

function Item({
  item,
  session,
  onChange,
}: {
  item: ItemView;
  session: SessionView;
  onChange: (item: ItemView) => void;
}) {
  const decide = useDecideItem();
  const [owner, setOwner] = useState(item.owner_user_id ?? "");
  const [text, setText] = useState(item.text);
  const settle = (status: "approved" | "denied") =>
    decide.mutate(
      { itemId: item.id, data: { status, owner_user_id: owner || null, text } },
      { onSuccess: onChange },
    );
  const open = item.status === "suggested";
  return (
    <li className="space-y-2 py-3 text-sm">
      {open ? (
        <>
          {item.added_by_hand ? (
            <Badge tone="neutral">Added by you · no owner yet</Badge>
          ) : null}
          <textarea
            aria-label="Action"
            value={text}
            onChange={(event) => setText(event.target.value)}
            rows={2}
            className="w-full rounded-md border border-line bg-surface px-2 py-1 text-sm text-fg"
          />
          <div className="flex flex-wrap items-center gap-2">
            <Select
              aria-label="For"
              value={owner}
              onChange={(event) => setOwner(event.target.value)}
              className="h-8 w-48"
            >
              <option value="">
                {item.owner_name ? `${item.owner_name}? pick who` : "Pick who"}
              </option>
              {session.people.map((person) => (
                <option key={person.id} value={person.id}>
                  {person.name}
                </option>
              ))}
            </Select>
            <Button
              size="sm"
              disabled={!owner || decide.isPending}
              onClick={() => settle("approved")}
            >
              Approve
            </Button>
            <Button
              size="sm"
              variant="secondary"
              disabled={decide.isPending}
              onClick={() => settle("denied")}
            >
              Deny
            </Button>
          </div>
          {decide.isError ? (
            <p className="text-xs text-danger">
              Couldn't save that one. Try again.
            </p>
          ) : null}
        </>
      ) : (
        <p className="flex flex-wrap items-center gap-2 text-fg">
          <Badge tone={item.status === "denied" ? "neutral" : "success"}>
            {item.status}
          </Badge>
          {item.added_by_hand ? (
            <Badge tone="neutral">Added by you</Badge>
          ) : null}
          {session.people.find((person) => person.id === item.owner_user_id)
            ?.name ?? item.owner_name}
          : {item.text}
          {item.due_on ? (
            <span className="text-xs text-fg-muted">
              · due {formatDay(item.due_on)}
            </span>
          ) : null}
        </p>
      )}
    </li>
  );
}

/** Add an action item by hand: approved on save when it has a person (task and bell), kept as "no owner yet" when not. */
function AddItem({
  session,
  onAdded,
}: {
  session: SessionView;
  onAdded: (item: ItemView) => void;
}) {
  const add = useAddItem();
  const [text, setText] = useState("");
  const [owner, setOwner] = useState("");
  const [due, setDue] = useState("");
  const save = () =>
    add.mutate(
      {
        sessionId: session.id,
        data: { text, owner_user_id: owner || null, due_on: due || null },
      },
      {
        onSuccess: (item) => {
          onAdded(item);
          setText("");
          setOwner("");
          setDue("");
        },
      },
    );
  return (
    <div className="space-y-2 rounded-md border border-line p-3">
      <label className="text-sm font-medium text-fg" htmlFor="review-add-text">
        Add action item
      </label>
      <textarea
        id="review-add-text"
        value={text}
        onChange={(event) => setText(event.target.value)}
        rows={2}
        className="w-full rounded-md border border-line bg-surface px-2 py-1 text-sm text-fg"
      />
      <div className="flex flex-wrap items-center gap-2">
        <Select
          aria-label="Who is it for"
          value={owner}
          onChange={(event) => setOwner(event.target.value)}
          className="h-8 w-48"
        >
          <option value="">No owner yet</option>
          {session.people.map((person) => (
            <option key={person.id} value={person.id}>
              {person.name}
            </option>
          ))}
        </Select>
        <input
          type="date"
          aria-label="Due date"
          value={due}
          onChange={(event) => setDue(event.target.value)}
          className="h-8 rounded-md border border-line bg-surface px-2 text-sm text-fg"
        />
        <Button
          size="sm"
          disabled={!text.trim() || add.isPending}
          onClick={save}
        >
          {owner ? "Add and send to My Day" : "Save, no owner yet"}
        </Button>
      </div>
      <p className="text-xs text-fg-muted">
        With a person picked it is approved now: a task on their My Day and a
        bell. With nobody, it is only saved.
      </p>
      {add.isError ? (
        <p className="text-xs text-danger">Couldn't save that. Try again.</p>
      ) : null}
    </div>
  );
}

/** One review: its items to approve, a way to add your own, and (from a note) to use calls like it every week. */
export function SessionBody({
  session,
  onChange,
}: {
  session: SessionView;
  onChange: (session: SessionView) => void;
}) {
  const queryClient = useQueryClient();
  const usual = useRememberUsualMeeting();
  const [remembered, setRemembered] = useState(false);
  const change = (item: ItemView) => {
    onChange({
      ...session,
      items: session.items.map((candidate) =>
        candidate.id === item.id ? item : candidate,
      ),
    });
    void queryClient.invalidateQueries({
      queryKey: ["/api/v2/sales-review/reviews/past"],
    });
  };
  const added = (item: ItemView) => {
    onChange({ ...session, items: [...session.items, item] });
    void queryClient.invalidateQueries({
      queryKey: ["/api/v2/sales-review/reviews/past"],
    });
  };
  return (
    <div className="space-y-3">
      <p className="text-sm font-medium text-fg">
        {session.title} · {formatDay(session.taken_on)}
      </p>
      {session.note_id ? (
        <Button
          size="sm"
          variant="secondary"
          disabled={remembered || usual.isPending}
          onClick={() =>
            usual.mutate(
              { data: { note_id: session.note_id } },
              { onSuccess: () => setRemembered(true) },
            )
          }
        >
          {remembered
            ? "Next week's call like this will be on top"
            : "Use meetings like this every week"}
        </Button>
      ) : null}
      {session.items.length ? (
        <ul className="divide-y divide-line-subtle">
          {session.items.map((item) => (
            <Item
              key={item.id}
              item={item}
              session={session}
              onChange={change}
            />
          ))}
        </ul>
      ) : (
        <EmptyState
          title="No action items yet"
          description="Notes with a Suggested next steps section fill this in. You can also add your own below."
        />
      )}
      <AddItem session={session} onAdded={added} />
    </div>
  );
}
