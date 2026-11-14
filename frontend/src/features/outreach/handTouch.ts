const HAND_CHANNELS = ["whatsapp", "imessage", "video_pitch"];
/** A step the rep sends themselves, from their own phone or app (gtm.modules.outreach.vocabulary HAND_CHANNELS). */
export const isHandTouch = (channel: string) => HAND_CHANNELS.includes(channel);

/** The one browser tab Open WhatsApp uses, so a second click reuses it instead of opening another. A tab the rep opened themselves can't be reused. */
export const WHATSAPP_TAB = "beacon-whatsapp-web";

/** WhatsApp Web with their number and the message filled in, or null when the number is too short to be one. */
export function whatsappWebHref(phone: string | null | undefined, text: string): string | null {
  const digits = (phone ?? "").replace(/\D/g, "");
  return digits.length >= 7 ? `https://web.whatsapp.com/send?phone=${digits}&text=${encodeURIComponent(text)}` : null;
}
