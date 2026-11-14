import { Rocket } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import type { CampaignStart, FinishedCampaign } from "@/shared/api/generated/model";
import { decideFinishedCampaign, dismissOutreachCampaign, startOutreachCampaign } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { formatNumber } from "@/shared/lib/format";
import { Button, Card, Select, Tag, Tooltip, toast } from "@/shared/ui";
import { PersonLink } from "./PersonLink";
import { roleLabel } from "./roleLabel";
import { personHref } from "@/shared/session/workspaceHref";

function Start({ start, onChanged }: { start: CampaignStart; onChanged: () => void }) {
  const [ticked, setTicked] = useState(() => new Set(start.contacts.filter((person) => person.ticked).map((person) => person.id)));
  const [template, setTemplate] = useState(start.template?.id ?? "");
  const [busy, setBusy] = useState(false);
  const act = async (work: () => Promise<void>, fallback: string) => {
    setBusy(true);
    try {
      await work();
      onChanged();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : fallback);
    } finally {
      setBusy(false);
    }
  };
  const begin = () =>
    act(async () => {
      const result = await startOutreachCampaign(start.task_id, { contact_ids: [...ticked], sequence_id: template || null });
      const started = `${formatNumber(result.enrolled)} started`;
      toast.success(result.queued ? `${started}, ${formatNumber(result.queued)} waiting for room` : started, { description: result.skipped[0] });
    }, "It didn't start");
  return (
    <li className="flex flex-col gap-2 px-4 py-3">
      <p className="text-sm font-medium break-words text-fg">Start campaign for {start.company_name}</p>
      {start.contacts.length ? (
        <ul className="flex flex-col gap-1">
          {start.contacts.map((person) => (
            <li key={person.id}>
              <label className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-sm text-fg">
                <input
                  type="checkbox"
                  className="size-3.5 accent-accent"
                  checked={ticked.has(person.id)}
                  disabled={!person.ok}
                  onChange={(event) => {
                    const next = new Set(ticked);
                    if (event.target.checked) next.add(person.id);
                    else next.delete(person.id);
                    setTicked(next);
                  }}
                />
                {/* Whoever isn't startable says why (replied, already in a campaign), and their name goes to what happened (5 Nov 2026). */}
                {person.reason ? (
                  <Link to={personHref(person.id, "activity")} target="_blank" rel="noopener noreferrer" className="break-words font-medium underline decoration-line underline-offset-2 hover:text-accent">
                    {person.name}
                  </Link>
                ) : (
                  <PersonLink id={person.id} name={person.name} className="break-words" />
                )}
                {person.title ? <span className="text-xs text-fg-muted">{person.title}</span> : null}
                {roleLabel(person.buying_role) ? <Tag>{roleLabel(person.buying_role)}</Tag> : null}
                {person.reason ? <span className="text-xs text-danger">{person.reason}</span> : null}
                {person.note ? <span className="text-xs text-fg-muted">{person.note}</span> : null}
              </label>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-fg-muted">No ready contacts yet. Prospecting may still be finding them.</p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Select aria-label="Template" value={template} onChange={(event) => setTemplate(event.target.value)} className="h-8 w-56">
          {start.templates.map((option) => (
            <option key={option.id} value={option.id}>
              {option.name}
            </option>
          ))}
        </Select>
        <Button size="sm" variant="primary" disabled={busy || !ticked.size} onClick={() => void begin()}>
          Start campaign
        </Button>
        <Button size="sm" variant="ghost" disabled={busy} onClick={() => void act(() => dismissOutreachCampaign(start.task_id), "It wasn't dismissed")}>
          Not now
        </Button>
      </div>
    </li>
  );
}

/** Accounts just assigned to this rep: the buyer and champion are ticked, and they choose who starts. */
export function CampaignStarts({ starts, waiting = 0, onChanged }: { starts: CampaignStart[]; waiting?: number; onChanged: () => void }) {
  // Accounts with nobody ready are a line, not a card: there's nothing to start until prospecting finds someone.
  const line = waiting ? <p className="text-xs text-fg-muted">{formatNumber(waiting)} more {waiting === 1 ? "account is" : "accounts are"} waiting on prospecting. They show here once someone's ready.</p> : null;
  if (!starts.length) return line;
  return (
    <>
      <Card>
        <h2 className="flex items-center gap-2 border-b border-line-subtle px-4 py-2.5 text-sm font-medium text-fg">
          <Rocket aria-hidden className="size-4 text-fg-muted" /> Campaigns to start <Tag className="tabular-nums">{starts.length}</Tag>
        </h2>
        <ul className="divide-y divide-line-subtle">
          {starts.map((start) => (
            <Start key={start.task_id} start={start} onChanged={onChanged} />
          ))}
        </ul>
      </Card>
      {line}
    </>
  );
}

/** Campaigns that reached the last step with no reply: the rep decides what happens next. */
export function FinishedCampaigns({ finished, onChanged }: { finished: FinishedCampaign[]; onChanged: () => void }) {
  const decide = async (item: FinishedCampaign, choice: "nurture" | "close") => {
    try {
      await decideFinishedCampaign(item.task_id, { choice });
      onChanged();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    }
  };
  if (!finished.length) return null;
  return (
    <Card>
      <h2 className="flex items-center gap-2 border-b border-line-subtle px-4 py-2.5 text-sm font-medium text-fg">
        Finished with no reply <Tag className="tabular-nums">{finished.length}</Tag>
      </h2>
      <ul className="divide-y divide-line-subtle">
        {finished.map((item) => (
          <li key={item.task_id} className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-2.5">
            <p className="min-w-0 flex-1 basis-56 text-sm break-words text-fg">
              <PersonLink id={item.contact_id} name={item.contact_name} /> {item.company_name ? <span className="text-fg-muted">{item.company_name}</span> : null}
            </p>
            <Tooltip content="They come back to this campaign in 90 days.">
              <Button size="sm" onClick={() => void decide(item, "nurture")}>
                Nurture
              </Button>
            </Tooltip>
            <Button size="sm" variant="ghost" onClick={() => void decide(item, "close")}>
              Close
            </Button>
          </li>
        ))}
      </ul>
    </Card>
  );
}
