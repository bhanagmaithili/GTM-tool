import { useEffect, useRef, useState } from "react";

import type { ChannelTemplate } from "@/shared/api/generated/model";
import { Field, Input, Select } from "@/shared/ui";
import type { TemplatePatch } from "../detail/templatePatch";
import { useChannelTemplate } from "./useChannelTemplate";

type Which = "motion" | "internal_chat_space";
type Draft = Partial<Pick<ChannelTemplate, Which>>;

// The option a saved motion text belongs to, by its M token ("M3 - SI partner leads" is the M3 option); a text that names no sales motion (for example "Be there") shows as Choose a motion.
const motionOf = (text: string | null | undefined, options: { value: string }[]): string => {
  const token = /(?<![A-Za-z0-9])M([1-5])(?![A-Za-z0-9])/i.exec(text ?? "")?.[1];
  return token ? (options.find((o) => o.value.toUpperCase().startsWith(`M${token}`))?.value ?? "") : "";
};

/** Template fields that live in another section than People: the sales Motion (Identity, the one place motion is set) and the Internal chat space name (Destination and publishing, only for that destination). They save with the page's one Save setup, like the rest of the template; this component only reports what is pending. */
export function TemplateFields({ channelId, which, readOnly, onPatch, resetKey }: { channelId: string; which: Which[]; readOnly: boolean; onPatch: (patch: TemplatePatch | null) => void; resetKey?: number }) {
  const { view } = useChannelTemplate(channelId);
  const [draft, setDraft] = useState<Draft | null>(null);
  const report = useRef(onPatch);
  report.current = onPatch;
  useEffect(() => { setDraft(null); }, [view, resetKey]); // a new answer from the server, or the page's Cancel, drops the local draft
  useEffect(() => { report.current(draft === null ? null : { template: draft }); }, [draft]);
  if (!view) return null;
  const locked = readOnly || !view.editable;
  const now = { motion: view.template?.motion ?? null, internal_chat_space: view.template?.internal_chat_space ?? null, ...draft };
  const set = (patch: Draft) => setDraft({ ...(draft ?? {}), ...patch });
  return (
    <>
      {which.includes("motion") ? (
        <div className="flex flex-col">
          <Field label="Motion" hint="The sales motion this channel's content is for (M1 to M5). The Brief agent reads it. It is the only place the sales motion is set.">
            <Select aria-label="Motion" value={motionOf(now.motion, view.options?.motions ?? [])} disabled={locked} onChange={(e) => set({ motion: e.target.value || null })}>
              <option value="">{now.motion && !motionOf(now.motion, view.options?.motions ?? []) ? `Needs M1 to M5 (saved: ${now.motion})` : "Choose a motion"}</option>{(view.options?.motions ?? []).map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
            </Select>
          </Field>
          {view.motion_defaulted && draft === null ? <p className="mt-1 text-xs text-fg-muted" data-testid="motion-default-note">Default, saved on the next Save.</p> : null}
        </div>
      ) : null}
      {which.includes("internal_chat_space") && view.allow_agent !== false ? (
        <Field label="Internal chat space (name only)" hint="Where an internal-chat message is shared. No default: type it. Needed before this channel can be approved.">
          <Input aria-label="Internal chat space (name only)" maxLength={120} value={now.internal_chat_space ?? ""} disabled={locked} onChange={(e) => set({ internal_chat_space: e.target.value || null })} />
        </Field>
      ) : null}
    </>
  );
}
