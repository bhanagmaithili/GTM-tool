import { Target } from "lucide-react";
import { Link } from "react-router-dom";

import type { PlanSettings, Scorecard } from "@/shared/api/generated/model";
import { Button, EmptyState } from "@/shared/ui";
import { AeScorecard } from "./AeScorecard";
import { SdrScorecard } from "./SdrScorecard";

interface Props {
  scorecard: Scorecard;
  settings: PlanSettings | undefined;
  self: boolean;
  canEdit: boolean;
}

/** Someone's scorecard: the SDR or AE view the plan measures them on, or a note that it doesn't. */
export function ScorecardView({ scorecard, settings, self, canEdit }: Props) {
  if (scorecard.sdr) {
    return <SdrScorecard card={scorecard.sdr} bands={settings?.sdr?.bands ?? [20, 70, 100]} gateLine={settings?.sdr?.activity_gate ?? 80} />;
  }
  if (scorecard.ae) {
    return <AeScorecard card={scorecard.ae} gates={settings?.ae?.gates ?? [40, 70, 100, 200]} gateLine={settings?.ae?.activity_gate ?? 80} />;
  }
  return (
    <EmptyState
      icon={Target}
      title={self ? "You're not on the sales plan" : `${scorecard.person.name} isn't on the sales plan`}
      description="The plan measures SDRs on points and AEs on first-year ACV. The Head of Sales chooses who it covers in Settings."
      action={
        canEdit ? (
          <Button asChild>
            <Link to="/settings/plan">Open plan settings</Link>
          </Button>
        ) : null
      }
    />
  );
}
