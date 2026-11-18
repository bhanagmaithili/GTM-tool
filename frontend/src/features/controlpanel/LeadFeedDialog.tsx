import { useState } from "react";

import { useCreateFeed, useChangeFeed } from "@/shared/api/generated/lead-feeds/lead-feeds";
import type { Feed, FeedList } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input, Select, Textarea, toast } from "@/shared/ui";
import { problem } from "./forms";

/** The lead fields a person is likely to map by hand; everything else is found by its column name. */
const MAPPABLE: [string, string][] = [
  ["email", "Email"], ["first_name", "First name"], ["last_name", "Last name"], ["name", "Full name"], ["company", "Company"], ["title", "Job title"],
  ["phone", "Phone"], ["country", "Country"], ["linkedin_url", "LinkedIn profile"], ["external_id", "Row id"], ["date", "Date"], ["campaign", "Campaign"],
];

/** Add or edit a lead feed: where it comes from, which sheet columns are which lead fields, and where its leads sit. */
export function LeadFeedDialog({ feed, keys, onClose }: { feed: Feed | null; keys: FeedList["keys"]; onClose: () => void }) {
  const [name, setName] = useState(feed?.name ?? "");
  const [channel, setChannel] = useState(feed?.channel ?? "");
  const [keyId, setKeyId] = useState(feed?.key_id ?? "");
  const [sheet, setSheet] = useState(feed?.sheet_url ?? "");
  const [form, setForm] = useState(feed?.form ?? "");
  const [dedupe, setDedupe] = useState(feed?.dedupe ?? "id_else_email_date");
  const [note, setNote] = useState(feed?.retire_note ?? "");
  const [map, setMap] = useState<Record<string, string>>(feed?.column_map ?? {});
  const create = useCreateFeed();
  const change = useChangeFeed();
  const busy = create.isPending || change.isPending;
  const ok = name.trim() && channel.trim() && keyId && form.trim();

  const save = () => {
    const column_map = Object.fromEntries(Object.entries(map).filter(([, v]) => v.trim()));
    const data = { name, channel, key_id: keyId, sheet_url: sheet || null, form, dedupe: dedupe as "id_else_email_date" | "email_date", retire_note: note || null, column_map };
    const done = { onSuccess: () => { toast.success("Lead feed saved"); onClose(); }, onError: (e: unknown) => toast.error(problem(e, "Couldn't save that feed.")) };
    if (feed) change.mutate({ feedId: feed.id, data }, done);
    else create.mutate({ data }, done);
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={feed ? "Edit lead feed" : "Add a lead feed"} description="Leads from this feed wait in the lead inbox, Marketing side. Nothing is sent to anyone." footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button disabled={!ok || busy} onClick={save}>Save</Button></>}>
      <div className="flex max-h-[60vh] flex-col gap-3 overflow-y-auto pr-1">
        <Field label="Name"><Input value={name} onChange={(e) => setName(e.target.value)} placeholder="LinkedIn leads sheet" /></Field>
        <Field label="Channel label" hint="How its leads are filed, for example linkedin_ads or other:Webinar sheet."><Input value={channel} onChange={(e) => setChannel(e.target.value)} placeholder="other:LinkedIn sheet" /></Field>
        <Field label="Integration key" hint="Made in Settings > Integrations. The feed's switch turns this key off.">
          <Select aria-label="Integration key" value={keyId} onChange={(e) => setKeyId(e.target.value)}>
            <option value="">Pick a key</option>
            {keys.map((k) => <option key={k.id} value={k.id} disabled={k.revoked && k.id !== feed?.key_id}>{k.name} ({k.prefix}…){k.revoked ? " (off)" : ""}</option>)}
          </Select>
        </Field>
        <Field label="Form or campaign name" hint="Each lead carries this name."><Input value={form} onChange={(e) => setForm(e.target.value)} /></Field>
        <Field label="Sheet link" hint="For reference only; the CRM never reads the sheet."><Input value={sheet} onChange={(e) => setSheet(e.target.value)} placeholder="https://docs.google.com/spreadsheets/…" /></Field>
        <fieldset className="flex flex-col gap-2 rounded-md border border-line p-3">
          <legend className="px-1 text-sm font-medium">Columns</legend>
          <p className="text-xs text-fg-muted">Type the sheet's column name only where it is not found by itself. Blank means automatic (Email, Work Email, First Name, Job Title and similar). Other columns are kept with the lead as the form's answers.</p>
          {MAPPABLE.map(([field, label]) => (
            <label key={field} className="grid grid-cols-[8rem_1fr] items-center gap-2 text-sm">
              {label}
              <Input aria-label={`${label} column`} value={map[field] ?? ""} onChange={(e) => setMap({ ...map, [field]: e.target.value })} placeholder="automatic" />
            </label>
          ))}
        </fieldset>
        <Field label="Same lead twice">
          <Select aria-label="Same lead twice" value={dedupe} onChange={(e) => setDedupe(e.target.value)}>
            <option value="id_else_email_date">By the row id; no id, by email and date</option>
            <option value="email_date">By email and date</option>
          </Select>
        </Field>
        <Field label="Retire when" hint="For example: when the LinkedIn API is live."><Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      </div>
    </Dialog>
  );
}
