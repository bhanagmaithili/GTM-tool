import { ListChecks, Plus } from "lucide-react";
import { useState } from "react";

import type { NotificationsOverview, RuleView } from "@/shared/api/generated/model";
import { deleteNotificationRule, switchNotificationRule, testNotificationRule } from "@/shared/api/generated/notifications/notifications";
import { isApiError } from "@/shared/api/http";
import { Badge, Button, Switch, Tag, toast } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";
import { RuleDialog } from "./RuleDialog";

function timingLabel(rule: RuleView, scheduled: string | null | undefined): string {
  if (rule.event === "event.pre_alert") return "14 and 3 days before the event";
  const schedule = rule.schedule;
  const at = `${schedule?.time ?? ""} ${(schedule?.timezone ?? "").replace(/_/g, " ")}`.trim();
  if (scheduled === "weekly") return `Weekly, ${at}`;
  if (scheduled === "daily") return `Daily, ${at}`;
  return rule.timing === "digest" ? `Daily digest, ${at}` : "Right away";
}

/** What sets off what. Starting rules can be changed and paused; only ones someone added can be deleted. */
export function RulesCard({ view, editable, onSaved }: { view: NotificationsOverview; editable: boolean; onSaved: (next: NotificationsOverview) => void }) {
  const [editing, setEditing] = useState<{ open: boolean; rule: RuleView | null }>({ open: false, rule: null });
  const [busy, setBusy] = useState<string | null>(null);
  const eventOf = (key: string) => view.events.find((event) => event.key === key);
  const spaceName = (id: string | null | undefined) => view.spaces.find((space) => space.id === id)?.name;
  const act = async (id: string, work: () => Promise<void>, fallback: string) => {
    setBusy(id);
    try {
      await work();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : fallback);
    } finally {
      setBusy(null);
    }
  };
  return (
    <SettingsCard
      title="Rules"
      icon={<ListChecks aria-hidden className="size-4 text-fg-muted" />}
      description="What sets off a post or an email, and who hears."
      actions={
        editable ? (
          <Button size="sm" onClick={() => setEditing({ open: true, rule: null })}>
            <Plus aria-hidden className="size-3.5" /> Add rule
          </Button>
        ) : null
      }
    >
      {view.rules.map((rule) => {
        const event = eventOf(rule.event);
        const space = spaceName(rule.chat_space_id);
        return (
          <div key={rule.id} className="flex flex-col gap-1.5 px-4 py-3">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex min-w-0 flex-wrap items-center gap-1.5 text-sm">
                <span className="font-medium break-words text-fg">{rule.name}</span>
                {space ? <Tag>{space}</Tag> : null}
                {Object.entries(rule.chat_space_by_workspace ?? {}).map(([side, id]) => (id && spaceName(id) ? <Tag key={side}>{`${side === "partner" ? "Partnerships" : "Marketing"}: ${spaceName(id)}`}</Tag> : null))}
                {rule.send_email ? <Tag>Email</Tag> : null}
                {rule.enabled ? null : <Badge tone="neutral">Paused</Badge>}
              </div>
              <div className="flex flex-wrap items-center gap-1">
                <Switch checked={Boolean(rule.enabled)} disabled={!editable || busy === rule.id} label={`${rule.name} is ${rule.enabled ? "on" : "paused"}`} onChange={(enabled) => void act(rule.id, async () => onSaved(await switchNotificationRule(rule.id, { enabled })), "Couldn't change the rule")} />
                {editable ? (
                  <>
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={busy === rule.id}
                      onClick={() =>
                        void act(
                          rule.id,
                          async () => {
                            toast.success((await testNotificationRule(rule.id)).detail);
                          },
                          "Couldn't send the test",
                        )
                      }
                    >
                      Test
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setEditing({ open: true, rule })}>
                      Edit
                    </Button>
                    {rule.key ? null : (
                      <Button size="sm" variant="ghost" disabled={busy === rule.id} onClick={() => void act(rule.id, async () => onSaved(await deleteNotificationRule(rule.id)), "Couldn't delete the rule")}>
                        Delete
                      </Button>
                    )}
                  </>
                ) : null}
              </div>
            </div>
            <p className="text-xs text-fg-muted">
              {event?.label ?? rule.event} · {timingLabel(rule, event?.scheduled)}
            </p>
            {rule.problem ? <p className="text-xs text-tag-amber-fg">{rule.problem}</p> : null}
          </div>
        );
      })}
      <RuleDialog open={editing.open} rule={editing.rule} view={view} onClose={() => setEditing((current) => ({ ...current, open: false }))} onSaved={onSaved} />
    </SettingsCard>
  );
}
