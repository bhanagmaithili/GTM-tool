import { useEffect, useState } from "react";

import { MOTION_NAMES, motionName } from "@/features/intake/side";
import { Field, Input, Select } from "@/shared/ui";

export interface ApproveAnswer {
  /** What goes with Approve: only the words that are filled. */
  data: { motion?: string; persona?: string } | undefined;
  /** False while a Draft step with an agent still lacks a motion or a persona, so Approve stays disabled. */
  ready: boolean;
}

interface Props {
  motion: string | null | undefined;
  persona: string | null | undefined;
  /** The sequence has a Draft step an agent writes: the Brief agent refuses to start without a motion (M1 to M5) and a persona. */
  needed: boolean;
  onChange: (answer: ApproveAnswer) => void;
}

const TOKEN = /(?<![A-Za-z0-9])M([1-5])(?![A-Za-z0-9])/i;
const tokenOf = (text: string | null | undefined) => {
  const found = TOKEN.exec(text ?? "");
  return found ? `M${found[1]}` : "";
};

/** On the approval screen: which sales motion (M1 to M5) the content serves and who it is for. The approver may not edit the sequence, so they say it here and it is saved as they approve. */
export function ApproveAudience({ motion, persona, needed, onChange }: Props) {
  const [token, setToken] = useState(tokenOf(motion));
  const [who, setWho] = useState(persona ?? "");
  useEffect(() => {
    const kept = tokenOf(motion) === token ? (motion ?? "").trim() : "";  // words already written with this very motion stay as they are
    const data = { ...(token ? { motion: kept || motionName(token) } : {}), ...(who.trim() ? { persona: who.trim() } : {}) };
    onChange({ data: Object.keys(data).length ? data : undefined, ready: !needed || Boolean(token && who.trim()) });
  }, [token, who, needed, motion, onChange]);

  return (
    <section aria-label="Motion and audience" className="flex flex-col gap-2">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Motion" hint={needed ? "Needed before this can be approved: the Brief agent won't start without a sales motion." : "Which sales motion this content serves. Optional here."}>
          <Select className="w-full" value={token} onChange={(event) => setToken(event.target.value)}>
            <option value="">Pick the sales motion</option>
            {Object.keys(MOTION_NAMES).map((key) => (
              <option key={key} value={key}>
                {motionName(key)}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Persona" hint={needed ? "Needed before this can be approved: who the content is for." : "Who the content is for. Optional here."}>
          <Input maxLength={300} value={who} onChange={(event) => setWho(event.target.value)} placeholder="Head of Implementation at a mid-size SaaS company" />
        </Field>
      </div>
      {needed && !(token && who.trim()) ? <p className="text-sm text-fg-muted">Pick the motion and say who it is for, then Approve.</p> : null}
    </section>
  );
}
