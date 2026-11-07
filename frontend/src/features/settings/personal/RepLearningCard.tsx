import { useQueryClient } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { useState } from "react";

import type { LearnedRule, LearnedRuleStatus } from "@/shared/api/generated/model";
import { answerRule, getGetRepLearningQueryKey, resetRepLearning, switchRepLearning, useGetRepLearning } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { Button, Skeleton, Switch, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";

const KIND_LABELS: Record<string, string> = { email: "Email", deal_email: "Deal email", linkedin_message: "LinkedIn message", linkedin_connect: "LinkedIn connection note", all: "When you send" };

/** What the CRM noticed in how you edit drafts, as plain rules. Nothing applies until you say OK, and they're yours alone. */
export function RepLearningCard() {
  const queryClient = useQueryClient();
  const query = useGetRepLearning();
  const [busy, setBusy] = useState(false);
  if (query.isLoading) return <Skeleton className="h-40" />;
  if (query.error || !query.data) return null;
  const view = query.data;
  const run = async (task: () => Promise<unknown>, done: string) => {
    setBusy(true);
    try {
      queryClient.setQueryData(getGetRepLearningQueryKey(), await task());
      toast.success(done);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save that");
    } finally {
      setBusy(false);
    }
  };
  const answer = (rule: LearnedRule, status: LearnedRuleStatus, done: string) => void run(() => answerRule(rule.id, { status }), done);
  return (
    <SettingsCard
      tour="rep-learning-card"
      title="My writing style"
      icon={<Sparkles aria-hidden className="size-4 text-fg-muted" />}
      description={`What the CRM noticed in how you edit and what you send, as plain rules: how long your messages run, how you greet and sign off, and when you send. Each waits for your OK, and only the ones you OK are given to the agent that writes your drafts. Nobody else's drafts use them. ${view.edits_kept} of your edits kept so far.`}
      actions={
        view.edits_kept > 0 || view.rules.length > 0 ? (
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => void run(() => resetRepLearning(), "Forgot what was learned")}>
            Forget it all
          </Button>
        ) : undefined
      }
    >
      {view.rules.length === 0 ? <p className="px-4 py-3 text-sm text-fg-muted">Nothing yet. A habit shows up here after a few similar edits.</p> : null}
      {view.rules.map((rule) => (
        <SettingRow key={rule.id} label={rule.text} description={`${KIND_LABELS[rule.message_type] ?? rule.message_type}. Seen in ${rule.evidence} ${rule.message_type === "all" ? "messages" : "messages or edits"}. ${rule.message_type === "all" ? "For you to see: it isn't used when writing. " : ""}${rule.status === "proposed" ? "Waiting for your OK." : rule.status === "active" ? "Being used." : "Off."}`}>
          <div className="flex gap-2">
            {rule.status === "proposed" ? (
              <>
                <Button size="sm" variant="primary" disabled={busy} onClick={() => answer(rule, "active", "Rule on")}>
                  OK, use it
                </Button>
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => answer(rule, "off", "Rule off")}>
                  Not for me
                </Button>
              </>
            ) : (
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => answer(rule, rule.status === "active" ? "off" : "active", rule.status === "active" ? "Rule off" : "Rule on")}>
                {rule.status === "active" ? "Turn off" : "Turn on"}
              </Button>
            )}
          </div>
        </SettingRow>
      ))}
      {view.can_switch ? (
        <SettingRow label="Learning from edits, for everyone" description="Off, no one's rules or examples go to the agent. What's already learned is kept.">
          <div data-tour="rep-learning-switch">
            <Switch checked={view.enabled} disabled={busy} label={view.enabled ? "On" : "Off"} onChange={(enabled) => void run(() => switchRepLearning({ enabled }), enabled ? "Learning on" : "Learning off")} />
          </div>
        </SettingRow>
      ) : null}
    </SettingsCard>
  );
}
