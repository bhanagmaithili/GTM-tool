import type { PickedAccount } from "@/features/accounts/AccountPicker";
import type { MeRead, PicklistOption } from "@/shared/api/generated/model";
import { isChannelComplete, parseChannel } from "@/shared/lib/channels";

export interface DealForm {
  name: string;
  account: PickedAccount | null;
  stage: string;
  priority: string;
  ae: string;
  sdr: string;
  geography: string;
  value: string;
  currency: string;
  meetingDate: string;
  meetingWith: string;
  meetingFrom: string;
  /** Only Referral or Partner: the CRM works out any other source. */
  source: string;
  marketing: boolean;
  /** Stored as "<channel>", "<channel>:<its option>", "events:<event>" or "other:<text>". */
  marketingSource: string;
}

export function emptyDealForm(me: MeRead | undefined, stage?: string, account?: PickedAccount): DealForm {
  return {
    name: account ? `${account.name} – Beacon` : "",
    account: account ?? null,
    stage: stage ?? "",
    priority: "",
    ae: me?.role === "ae" ? me.id : "",
    sdr: me?.role === "sdr" ? me.id : "",
    geography: "",
    value: "",
    currency: "USD",
    meetingDate: "",
    meetingWith: "",
    meetingFrom: "",
    source: "",
    marketing: false,
    marketingSource: "",
  };
}

/** A Marketing Lead (MQL) stage hasn't had its meeting yet, so those fields wait. */
export function isMqlStage(stageLabel: string): boolean {
  return stageLabel.toLowerCase().includes("marketing lead");
}

/** What still needs filling in (a partner deal has no meeting-booked-with/from: those are Sales' qualification); a marketing channel with options needs one picked, as new marketing leads do. */
export function missingFields(form: DealForm, stageLabel: string, channels?: PicklistOption[], partner = false): string[] {
  const mql = isMqlStage(stageLabel);
  const source = form.marketingSource;
  const sourceMissing = channels ? !isChannelComplete(source, channels) : !source.trim() || (source.includes(":") && !parseChannel(source).detail.trim());
  return [
    !form.name.trim() && "deal name",
    !form.account && "account",
    !form.ae && "AE",
    !form.sdr && "SDR",
    !mql && !partner && !form.meetingWith && "meeting booked with",
    !mql && !partner && !form.meetingFrom && "meeting booked from",
    !mql && !form.meetingDate && "date of meeting",
    form.marketing && sourceMissing && "marketing source",
  ].filter((item): item is string => Boolean(item));
}
