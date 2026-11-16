import { useState } from "react";

import type { MarketingBriefWrite } from "@/shared/api/generated/model";
import { useListMarketingCampaigns } from "@/shared/api/generated/marketing-campaigns/marketing-campaigns";
import { useListMarketingAssets } from "@/shared/api/generated/marketing-assets/marketing-assets";
import { useListPrograms } from "@/shared/api/generated/tasks/tasks";
import { Button, Field, Input, Select, Textarea } from "@/shared/ui";

type Props = { day?: string; saving: boolean; onSave: (body: MarketingBriefWrite) => void; onCancel: () => void };

/** Add a brief: what to make, for whom, by when. Ticking "Make a draft asset" creates the record the finished piece will use. */
export function BriefForm({ day, saving, onSave, onCancel }: Props) {
  const programs = useListPrograms({ query: { retry: false } }).data ?? [];
  const kinds = useListMarketingAssets(undefined, { query: { retry: false } }).data?.kinds ?? [];
  const [title, setTitle] = useState("");
  const [program, setProgram] = useState("");
  const [channel, setChannel] = useState("");
  const [goal, setGoal] = useState("");
  const [audience, setAudience] = useState("");
  const [dueOn, setDueOn] = useState(day ?? "");
  const [assetKind, setAssetKind] = useState("");
  const [campaignId, setCampaignId] = useState("");
  const campaigns = useListMarketingCampaigns({ query: { retry: false } }).data?.items ?? [];
  const channels = programs.find((p) => p.value === program)?.channels ?? [];

  return (
    <form
      aria-label="Add brief"
      className="grid gap-3 border-b border-line-subtle px-4 py-3 md:grid-cols-2"
      onSubmit={(event) => {
        event.preventDefault();
        if (!title.trim()) return;
        onSave({ title, program: program || null, channel: channel || null, goal: goal.trim() || null, audience: audience.trim() || null, due_on: dueOn || null, asset_kind: assetKind || null, campaign_id: campaignId || null });
      }}
    >
      <Field label="Title">
        <Input value={title} onChange={(event) => setTitle(event.target.value)} />
      </Field>
      <Field label="Due date">
        <Input type="date" value={dueOn} onChange={(event) => setDueOn(event.target.value)} />
      </Field>
      <Field label="Program">
        <Select value={program} onChange={(event) => { setProgram(event.target.value); setChannel(""); }}>
          <option value="">None</option>
          {programs.map((p) => (
            <option key={p.value} value={p.value}>
              {p.label}
            </option>
          ))}
        </Select>
      </Field>
      <Field label="Channel">
        <Select value={channel} onChange={(event) => setChannel(event.target.value)} disabled={!channels.length}>
          <option value="">None</option>
          {channels.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </Select>
      </Field>
      <Field label="Goal">
        <Textarea rows={2} value={goal} onChange={(event) => setGoal(event.target.value)} />
      </Field>
      <Field label="Audience">
        <Textarea rows={2} value={audience} onChange={(event) => setAudience(event.target.value)} />
      </Field>
      <Field label="Campaign">
        <Select value={campaignId} onChange={(event) => setCampaignId(event.target.value)}>
          <option value="">None</option>
          {campaigns.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </Select>
      </Field>
      <Field label="Make a draft asset">
        <Select value={assetKind} onChange={(event) => setAssetKind(event.target.value)}>
          <option value="">No asset yet</option>
          {kinds.map((k) => (
            <option key={k.value} value={k.value}>
              {k.label}
            </option>
          ))}
        </Select>
      </Field>
      <div className="flex items-end gap-2">
        <Button type="submit" variant="primary" size="sm" disabled={!title.trim() || saving}>
          Save brief
        </Button>
        <Button type="button" variant="ghost" size="sm" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
