import type { ReviewResult } from "./generated/model";
import { apiFetch } from "./http";

/** A spoken comment on one account or a bulk selection. Uploads go through the classic API. */
export function uploadVoiceComment(audio: Blob, accountIds: string[], purpose: "comment" | "note") {
  const form = new FormData();
  form.append("audio", new File([audio], `comment-${Date.now()}.webm`, { type: audio.type || "audio/webm" }));
  accountIds.forEach((id) => form.append("account_ids", id));
  form.append("purpose", purpose);
  return apiFetch<ReviewResult>("/api/v1/sourcing/voice-comments", { method: "POST", body: form });
}
