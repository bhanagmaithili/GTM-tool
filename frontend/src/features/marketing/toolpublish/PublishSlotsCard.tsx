import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getListContentPublishSlotsQueryKey, useChangeContentPublishSlot, useListContentPublishSlots } from "@/shared/api/generated/content/content";
import type { PublishSlotView } from "@/shared/api/generated/model";
import { useMe } from "@/shared/session/me";
import { Button, Dialog, EmptyState, ErrorState, Field, Input, Skeleton, Switch, Tag, toast } from "@/shared/ui";
import { CtaLinksField } from "./CtaLinksField";
import { NewsletterSettings } from "./NewsletterSettings";
import { checkCtaLinks } from "./ctaLinks";
import { SEND_CONFIRM, SLOT_CONFIRM, SLOT_NOTE } from "./labels";

const say = (error: unknown) => toast.error(error instanceof Error ? error.message : "That didn't go through");
const text = (value: unknown) => (Array.isArray(value) ? value.join(", ") : value == null ? "" : String(value));

/** Admins: switch each publish slot on or off and keep its NON-SECRET settings (a list id, a sender, internal test addresses). There are no key fields: keys belong to the tool's connection in Settings > Integrations. Everyone else reads. */
export function PublishSlotsCard() {
  const slots = useListContentPublishSlots();
  const { data: me } = useMe();
  const admin = Boolean(me?.is_admin) && !me?.view_only;
  if (slots.isLoading) return <Skeleton className="h-24 w-full" />;
  if (slots.isError) return <ErrorState title="The publish slots didn't load" action={<Button onClick={() => void slots.refetch()}>Try again</Button>} />;
  if (!slots.data?.length) return <EmptyState title="No publish slots" description="No tool is built to publish to yet." />;
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm text-fg-muted">Every slot is off to begin with. Nothing is posted or sent until a slot is on and the piece's owner clicks its button. A person sends from the tool itself.</p>
      {slots.data.map((slot) => (
        <SlotRow key={slot.key} slot={slot} admin={admin} />
      ))}
    </div>
  );
}

export function SlotRow({ slot, admin }: { slot: PublishSlotView; admin: boolean }) {
  const client = useQueryClient();
  const change = useChangeContentPublishSlot();
  const [asking, setAsking] = useState(false);
  const [form, setForm] = useState<Record<string, string>>({});
  const reload = () => void client.invalidateQueries({ queryKey: getListContentPublishSlotsQueryKey() });
  const turn = async (enabled: boolean) => {
    setAsking(false);
    try {
      await change.mutateAsync({ key: slot.key, data: { enabled } });
      toast.success(enabled ? `${slot.tool} is on` : `${slot.tool} is off`);
    } catch (error) {
      say(error);
    }
    reload();
  };
  const keep = async () => {
    try {
      await change.mutateAsync({ key: slot.key, data: { settings: form } });
      toast.success("Settings saved");
      setForm({});
    } catch (error) {
      say(error);
    }
    reload();
  };
  const settings = slot.settings as Record<string, unknown>;
  return (
    <section aria-label={slot.tool} className="flex flex-col gap-2 rounded-lg border border-line p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex flex-wrap items-center gap-2 text-sm font-medium">
          {slot.tool} <Tag color={slot.enabled ? "green" : "gray"}>{slot.enabled ? "On" : "Off"}</Tag>
          <Tag color={slot.connected ? "teal" : "amber"}>{slot.connected ? "Connected" : "Not connected"}</Tag>
        </h3>
        {admin ? <Switch label={`${slot.tool} on or off`} checked={slot.enabled} disabled={change.isPending} onChange={(next) => (next ? setAsking(true) : void turn(false))} /> : null}
      </div>
      {SLOT_NOTE[slot.key] ? <p className="text-sm text-fg-muted">{SLOT_NOTE[slot.key]}</p> : null}
      {!slot.connected && slot.why_not ? <p className="text-sm text-fg-muted">{slot.why_not}</p> : null}
      {slot.setting_names.map((name) =>
        name === "cta_links" && admin ? (
          <CtaLinksField key={name} value={form[name] ?? text(settings[name])} onChange={(next) => setForm({ ...form, [name]: next })} />
        ) : admin ? (
          <Field key={name} label={name.replace(/_/g, " ")}>
            <Input value={form[name] ?? text(settings[name])} onChange={(event) => setForm({ ...form, [name]: event.target.value })} />
          </Field>
        ) : (
          <p key={name} className="text-sm text-fg-muted">
            {name === "cta_links" ? "Link for CTA button names" : name.replace(/_/g, " ")}: {text(settings[name]) || "not set"}
          </p>
        ),
      )}
      {admin && slot.setting_names.length > 0 ? (
        <div>
          <Button disabled={change.isPending || Object.keys(form).length === 0 || Boolean(checkCtaLinks(form.cta_links ?? ""))} onClick={() => void keep()}>
            Save settings
          </Button>
        </div>
      ) : null}
      {slot.key === "marketing.email_publish" ? <NewsletterSettings admin={admin} /> : null}
      {asking ? (
        <Dialog
          open
          onOpenChange={(open) => !open && setAsking(false)}
          title={`Turn on ${slot.tool}?`}
          description={SLOT_CONFIRM[slot.key] ?? SEND_CONFIRM}
          footer={
            <>
              <Button onClick={() => setAsking(false)}>Cancel</Button>
              <Button variant="primary" onClick={() => void turn(true)}>
                Turn it on
              </Button>
            </>
          }
        >
          <p className="text-sm text-fg-muted">Nothing is posted until an owner clicks the button on a piece.</p>
        </Dialog>
      ) : null}
    </section>
  );
}
