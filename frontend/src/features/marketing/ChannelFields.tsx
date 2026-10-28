import { Link } from "react-router-dom";

import type { PicklistOption } from "@/shared/api/generated/model";
import { channelFor, channelProblem, parseChannel, secondChoices, secondKind, serializeChannel } from "@/shared/lib/channels";
import { useMe } from "@/shared/session/me";
import { Field, Input, Select } from "@/shared/ui";
import { CHANNELS_SETTINGS, useRefreshChannelsOnReturn } from "./useChannels";

interface Props {
  /** Stored form: "google_ads", "linkedin_ads:Q4 Lead Gen", "events:<event>" or "other:<text>". */
  value: string;
  onChange: (value: string) => void;
  channels: PicklistOption[] | undefined;
  events: string[] | undefined;
  /** After a save attempt: say what's still missing. */
  invalid?: boolean;
  label?: string;
}

/** A marketing channel, then what it asks for next: one of its own options, the event, or a description. */
export function ChannelFields({ value, onChange, channels, events, invalid, label = "Channel" }: Props) {
  const { data: me } = useMe();
  const refreshOnReturn = useRefreshChannelsOnReturn();
  // Anyone signed in edits the channels and their options (as in main), in Settings; the link opens it beside the form.
  const editLink = me && !me.impersonated_by ? (
    <Link to={CHANNELS_SETTINGS} target="_blank" rel="noreferrer" onClick={refreshOnReturn} className="text-accent hover:underline">
      Edit channels and their options
    </Link>
  ) : undefined;
  const { base, detail } = parseChannel(value);
  const channel = channelFor(channels, base);
  const kind = secondKind(channel, detail);
  const problem = invalid ? channelProblem(value, channels) : null;
  const set = (nextBase: string, nextDetail = "") => onChange(serializeChannel(nextBase, nextDetail, channels));
  const choices = secondChoices(channel, events, detail);

  return (
    <>
      <Field label={label} hint={editLink} error={problem && !channel ? problem : undefined}>
        <Select value={channel ? base : ""} onChange={(event) => set(event.target.value)}>
          <option value="">Where did they come from?</option>
          {(channels ?? []).map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </Select>
      </Field>
      {channel && kind === "text" ? (
        <Field label="Which channel" error={problem ?? undefined}>
          <Input value={detail} onChange={(event) => set(base, event.target.value)} placeholder="Partner referral" />
        </Field>
      ) : channel && kind !== "none" ? (
        <Field label={kind === "event" ? "Event" : `${channel.label} option`} hint={channel.hint ?? undefined} error={problem ?? undefined}>
          <Select value={detail} onChange={(event) => set(base, event.target.value)}>
            <option value="">{kind === "event" ? "Pick the event" : "Pick the option"}</option>
            {choices.map((choice) => (
              <option key={choice} value={choice}>
                {choice}
              </option>
            ))}
          </Select>
        </Field>
      ) : null}
    </>
  );
}
