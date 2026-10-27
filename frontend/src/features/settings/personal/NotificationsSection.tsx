import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, Smartphone } from "lucide-react";
import { useState } from "react";

import { isApiError } from "@/shared/api/http";
import { sendTestPush } from "@/shared/api/legacyCalls";
import { disablePush, enablePush, getSubscriptionState } from "@/shared/lib/push";
import { Button, Skeleton, Tag, toast } from "@/shared/ui";
import type { SectionProps } from "../sectionProps";
import { SettingRow, SettingsCard } from "../ui/SettingsCard";

const isPhone = () => typeof window !== "undefined" && navigator.maxTouchPoints > 0 && window.matchMedia("(max-width: 900px)").matches;

/** Click Call on your laptop and your phone rings with the number ready to dial. */
export function NotificationsSection(_props: SectionProps) {
  const queryClient = useQueryClient();
  const phone = isPhone();
  // Checked fresh each time the section opens: permission can change in the browser behind our back.
  const state = useQuery({ queryKey: ["settings-push-state"], queryFn: getSubscriptionState, enabled: phone, staleTime: 0 });
  const [busy, setBusy] = useState(false);
  const s = state.data;

  const toggle = async () => {
    setBusy(true);
    try {
      const result = s?.subscribed ? await disablePush() : await enablePush();
      if (result.ok) toast.success(s?.subscribed ? "Call notifications are off on this phone" : "Call notifications are on for this phone");
      else toast.error("That didn't work", { description: result.reason });
      await queryClient.invalidateQueries({ queryKey: ["settings-push-state"] });
    } finally {
      setBusy(false);
    }
  };
  const test = async () => {
    try {
      const result = await sendTestPush();
      if (!result.configured) toast.error("Notifications aren't set up on the server yet");
      else if (!result.total) toast.error("No phone is registered yet", { description: "Turn notifications on from your phone first." });
      else toast.success(`Test sent to ${result.sent} device${result.sent === 1 ? "" : "s"}`, { description: result.removed ? "An expired phone was removed." : undefined });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't send a test");
    }
  };

  return (
    <SettingsCard
      title="Ring my phone when I click Call"
      icon={<BellRing aria-hidden className="size-4 text-fg-muted" />}
      description="Click Call on a prospect at your desk and your phone gets a notification that opens the dialer with the number filled in."
      actions={
        <Button size="sm" variant="ghost" onClick={() => void test()}>
          Send a test
        </Button>
      }
    >
      {!phone ? (
        <SettingRow
          label={
            <span className="inline-flex items-center gap-2">
              <Smartphone aria-hidden className="size-4 text-fg-muted" /> Turn it on from your phone
            </span>
          }
          description="Open Beacon on your phone, go to Settings → Notifications and tap Turn on. On an iPhone, add Beacon to your Home Screen first (Share → Add to Home Screen): iOS only notifies installed apps."
        />
      ) : state.isLoading ? (
        <Skeleton className="m-4 h-24" />
      ) : (
        <>
          <SettingRow label="This phone" description={s?.reason ?? (s?.subscribed ? "Notifications for calls arrive here." : "Not receiving call notifications yet.")}>
            <Button size="sm" variant={s?.subscribed ? "secondary" : "primary"} disabled={busy || !s?.supported} onClick={() => void toggle()}>
              {busy ? "Working…" : s?.subscribed ? "Turn off" : "Turn on"}
            </Button>
          </SettingRow>
          <SettingRow label="Checks" description="All three must pass for notifications to arrive.">
            <span className="flex flex-wrap gap-1.5">
              <Tag color={s?.supported ? "green" : "red"}>{s?.supported ? "Browser supports it" : "Browser can't"}</Tag>
              <Tag color={s?.configured ? "green" : "red"}>{s?.configured ? "Server ready" : "Server not set up"}</Tag>
              <Tag color={s?.permission === "granted" ? "green" : s?.permission === "denied" ? "red" : "amber"}>
                {s?.permission === "granted" ? "Allowed" : s?.permission === "denied" ? "Blocked in browser settings" : "Not asked yet"}
              </Tag>
            </span>
          </SettingRow>
        </>
      )}
    </SettingsCard>
  );
}
