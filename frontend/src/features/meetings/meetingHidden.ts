import type { MeetingHidden } from "@/shared/api/generated/model";

type Hidden = MeetingHidden | null | undefined;

/** Linking one of these to an account brings it back as work; until then someone can still say it doesn't matter. */
export const needsAccount = (hidden: Hidden) => hidden?.kind === "no_account" || hidden?.kind === "many_companies";
export const canIgnore = (hidden: Hidden) => !hidden || needsAccount(hidden);
