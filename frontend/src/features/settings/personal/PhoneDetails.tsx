import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { isApiError } from "@/shared/api/http";
import { sendTestPush } from "@/shared/api/legacyCalls";
import { disablePush, enablePush, getSubscriptionState } from "@/shared/lib/push";
import { Button, Skeleton, Tag, toast } from "@/shared/ui";
import { PHONES_KEY } from "./connections";

const isPhone = () => typeof window !== "undefined" && navigator.maxTouchPoints > 0 && window.matchMedia("(max-width: 900px)").matches;

/** Turn call notifications on for this phone, or, at a desk, how to do it from the phone; and a test either way. */
export function PhoneDetails() {
  const queryClient = useQueryClient();
  const phone = isPhone();
  // Checked fresh each time: permission can change in the browser behind our back.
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
      await queryClient.invalidateQueries({ queryKey: PHONES_KEY });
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

  if (!phone) {
    return (
      <div className="flex flex-col gap-2">
        <ol className="list-decimal pl-5 text-sm text-fg-muted">
          <li>Open Beacon on your phone and sign in.</li>
          <li>On an iPhone, add it to your Home Screen first (Share → Add to Home Screen): iOS only notifies installed apps.</li>
          <li>Go to Settings → Connections → Your phone and tap Turn on.</li>
        </ol>
        <Button size="sm" variant="ghost" className="self-start" onClick={() => void test()}>
          Send a test
        </Button>
      </div>
    );
  }
  if (state.isLoading) return <Skeleton className="h-16" />;
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm text-fg-muted">{s?.reason ?? (s?.subscribed ? "Calls ring this phone." : "This phone doesn't ring yet.")}</p>
      <span className="flex flex-wrap gap-1.5">
        <Tag color={s?.supported ? "green" : "red"}>{s?.supported ? "Browser supports it" : "Browser can't"}</Tag>
        <Tag color={s?.configured ? "green" : "red"}>{s?.configured ? "Server ready" : "Server not set up"}</Tag>
        <Tag color={s?.permission === "granted" ? "green" : s?.permission === "denied" ? "red" : "amber"}>
          {s?.permission === "granted" ? "Allowed" : s?.permission === "denied" ? "Blocked in browser settings" : "Not asked yet"}
        </Tag>
      </span>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant={s?.subscribed ? "secondary" : "primary"} disabled={busy || !s?.supported} onClick={() => void toggle()}>
          {busy ? "Working…" : s?.subscribed ? "Turn off" : "Turn on"}
        </Button>
        <Button size="sm" variant="ghost" onClick={() => void test()}>
          Send a test
        </Button>
      </div>
    </div>
  );
}
