import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getListContentNewslettersQueryKey, useCreateContentNewsletter, useListContentTemplates } from "@/shared/api/generated/content/content";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { Button, Dialog, Field, Input, Select, toast } from "@/shared/ui";

const CADENCE = [
  ["weekly", "Weekly"],
  ["fortnightly", "Every two weeks"],
  ["monthly", "Monthly"],
  ["custom", "Every N days"],
] as const;
const EMPTY = { name: "", cadence: "monthly", days: "", start: "", channel: "", owner: "", approver: "", list: "", senderName: "", senderEmail: "", replyTo: "", tests: "", mailbox: "" };

/** Admins: make a newsletter in one form. It creates a DRAFT sequence from the Newsletter template (name, cadence, owner, approver) and the newsletter's own Brevo list and sender. Nothing is sent or scheduled, and the Brevo slot is not touched. */
export function NewNewsletter() {
  const client = useQueryClient();
  const create = useCreateContentNewsletter();
  const team = useListTeamMembers();
  const templates = useListContentTemplates();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState(EMPTY);
  const channels = templates.data?.find((t) => t.key === "newsletter")?.plan_channels ?? [];
  const set = (name: keyof typeof EMPTY) => (event: { target: { value: string } }) => setForm({ ...form, [name]: event.target.value });
  const channel = form.channel || channels[0] || "Newsletter";
  const ready = form.name.trim() !== "" && form.start !== "" && (form.cadence !== "custom" || Number(form.days) > 0);
  const save = async () => {
    try {
      await create.mutateAsync({
        data: {
          name: form.name.trim(),
          cadence: form.cadence as (typeof CADENCE)[number][0],
          interval_days: form.cadence === "custom" ? Number(form.days) : null,
          start_date: form.start,
          channel,
          owner_id: form.owner || null,
          approver_id: form.approver || null,
          delivery: {
            list_id: form.list.trim() ? Number(form.list) : null,
            sender_name: form.senderName,
            sender_email: form.senderEmail,
            reply_to: form.replyTo,
            reply_mailbox: form.mailbox,
            test_addresses: form.tests.split(",").map((a) => a.trim()).filter(Boolean),
          },
        },
      });
      toast.success("Newsletter added as a draft sequence");
      setOpen(false);
      setForm(EMPTY);
      void client.invalidateQueries({ queryKey: getListContentNewslettersQueryKey() });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't go through");
    }
  };
  return (
    <>
      <div>
        <Button onClick={() => setOpen(true)}>Add newsletter</Button>
      </div>
      {open ? (
        <Dialog
          open
          onOpenChange={(next) => !next && setOpen(false)}
          title="Add a newsletter"
          description="Makes a draft sequence from the Newsletter template, with its own Brevo list and sender. Nothing is sent or scheduled. Leave a box empty to use the Brevo slot's value."
          footer={
            <>
              <Button onClick={() => setOpen(false)}>Cancel</Button>
              <Button variant="primary" disabled={!ready || create.isPending} onClick={() => void save()}>
                Add newsletter
              </Button>
            </>
          }
        >
          <div className="flex flex-col gap-2">
            <Field label="Newsletter name"><Input value={form.name} onChange={set("name")} /></Field>
            <Field label="How often">
              <Select className="w-full" value={form.cadence} onChange={set("cadence")}>
                {CADENCE.map(([value, label]) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </Select>
            </Field>
            {form.cadence === "custom" ? <Field label="Days between issues"><Input value={form.days} onChange={set("days")} /></Field> : null}
            <Field label="First issue's period starts"><Input type="date" value={form.start} onChange={set("start")} /></Field>
            {channels.length > 1 ? (
              <Field label="Plan channel">
                <Select className="w-full" value={channel} onChange={set("channel")}>
                  {channels.map((name) => (
                    <option key={name} value={name}>{name}</option>
                  ))}
                </Select>
              </Field>
            ) : null}
            <Field label="Owner (empty: the plan channel's owner, else you)">
              <Select className="w-full" value={form.owner} onChange={set("owner")}>
                <option value="">Default</option>
                {team.data?.map((person) => (
                  <option key={person.id} value={person.id}>{person.name}</option>
                ))}
              </Select>
            </Field>
            <Field label="Approver (empty: the head of marketing)">
              <Select className="w-full" value={form.approver} onChange={set("approver")}>
                <option value="">Default</option>
                {team.data?.map((person) => (
                  <option key={person.id} value={person.id}>{person.name}</option>
                ))}
              </Select>
            </Field>
            <Field label="Brevo list number"><Input value={form.list} onChange={set("list")} /></Field>
            <Field label="Sender name"><Input value={form.senderName} onChange={set("senderName")} /></Field>
            <Field label="Sender address"><Input value={form.senderEmail} onChange={set("senderEmail")} /></Field>
            <Field label="Reply-to address"><Input value={form.replyTo} onChange={set("replyTo")} /></Field>
            <Field label="Test addresses (internal, comma separated)"><Input value={form.tests} onChange={set("tests")} /></Field>
            <Field label="Reply mailbox"><Input value={form.mailbox} onChange={set("mailbox")} /></Field>
          </div>
        </Dialog>
      ) : null}
    </>
  );
}
