import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getListContentNewslettersQueryKey, useChangeContentNewsletter, useListContentNewsletters } from "@/shared/api/generated/content/content";
import type { NewsletterItem } from "@/shared/api/generated/model";
import { Button, Field, Input, toast } from "@/shared/ui";
import { NewNewsletter } from "./NewNewsletter";

const NAMES = ["list_id", "sender_name", "sender_email", "reply_to", "test_addresses", "reply_mailbox"] as const;
type Name = (typeof NAMES)[number];
const LABEL: Record<Name, string> = { list_id: "Brevo list number", sender_name: "Sender name", sender_email: "Sender address", reply_to: "Reply-to address", test_addresses: "Test addresses (internal, comma separated)", reply_mailbox: "Reply mailbox" };
const shown = (item: NewsletterItem, name: Name) => {
  const value = item.delivery[name];
  return Array.isArray(value) ? value.join(", ") : value == null ? "" : String(value);
};

/** Under the Brevo slot: each newsletter's OWN list and sender. Empty means the Brevo slot's value is used. Admins edit; everyone in Marketing reads. An admin adds a new newsletter here. */
export function NewsletterSettings({ admin }: { admin: boolean }) {
  const list = useListContentNewsletters();
  if (!list.data?.length)
    return (
      <div className="flex flex-col gap-2">
        <p className="text-sm text-fg-muted">No newsletter has its own settings yet. Until you add one, every newsletter uses the values above.</p>
        {admin ? <NewNewsletter /> : null}
      </div>
    );
  return (
    <div className="flex flex-col gap-2">
      <h4 className="text-sm font-medium">Newsletters</h4>
      <p className="text-sm text-fg-muted">Each newsletter can have its own Brevo list and sender. Leave a box empty to use the value above. Nothing is sent or scheduled from here.</p>
      {list.data.map((item) => (
        <Row key={item.sequence_id} item={item} admin={admin} />
      ))}
      {admin ? <NewNewsletter /> : null}
    </div>
  );
}

function Row({ item, admin }: { item: NewsletterItem; admin: boolean }) {
  const client = useQueryClient();
  const change = useChangeContentNewsletter();
  const [form, setForm] = useState<Partial<Record<Name, string>>>({});
  const value = (name: Name) => form[name] ?? shown(item, name);
  const keep = async () => {
    const number = value("list_id").trim();
    try {
      await change.mutateAsync({
        sequenceId: item.sequence_id,
        data: {
          list_id: number ? Number(number) : null,
          sender_name: value("sender_name"),
          sender_email: value("sender_email"),
          reply_to: value("reply_to"),
          reply_mailbox: value("reply_mailbox"),
          test_addresses: value("test_addresses").split(",").map((a) => a.trim()).filter(Boolean),
        },
      });
      toast.success("Newsletter settings saved");
      setForm({});
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't go through");
    }
    void client.invalidateQueries({ queryKey: getListContentNewslettersQueryKey() });
  };
  return (
    <section aria-label={item.name} className="flex flex-col gap-2 rounded-md border border-line p-2">
      <h5 className="text-sm font-medium">
        {item.name} <span className="font-normal text-fg-muted">({item.rhythm})</span>
      </h5>
      {NAMES.map((name) =>
        admin ? (
          <Field key={name} label={`${item.name}: ${LABEL[name]}`}>
            <Input value={value(name)} onChange={(event) => setForm({ ...form, [name]: event.target.value })} />
          </Field>
        ) : (
          <p key={name} className="text-sm text-fg-muted">
            {LABEL[name]}: {shown(item, name) || "uses the Brevo slot's value"}
          </p>
        ),
      )}
      {admin ? (
        <div>
          <Button disabled={change.isPending || Object.keys(form).length === 0} onClick={() => void keep()}>
            Save {item.name}
          </Button>
        </div>
      ) : null}
    </section>
  );
}
