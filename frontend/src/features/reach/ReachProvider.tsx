import { useMemo, useState, type ReactNode } from "react";

import { CallScreen, type CallTarget } from "@/features/calls/CallScreen";
import { EmailDialog } from "./EmailDialog";
import { LinkedInDialog } from "./LinkedInDialog";
import { ReachContext, type EmailTarget, type LinkedInTarget } from "./reach";

/** Holds the Email, Call and LinkedIn windows for the whole app, so no page keeps its own. */
export function ReachProvider({ children }: { children: ReactNode }) {
  const [email, setEmail] = useState<EmailTarget | null>(null);
  const [linkedin, setLinkedIn] = useState<LinkedInTarget | null>(null);
  const [call, setCall] = useState<CallTarget | null>(null);
  const reach = useMemo(() => ({ email: setEmail, linkedin: setLinkedIn, call: setCall }), []);
  return (
    <ReachContext.Provider value={reach}>
      {children}
      <CallScreen target={call} onClose={() => setCall(null)} />
      {email ? <EmailDialog target={email} onClose={() => setEmail(null)} /> : null}
      {linkedin ? <LinkedInDialog target={linkedin} onClose={() => setLinkedIn(null)} /> : null}
    </ReachContext.Provider>
  );
}
