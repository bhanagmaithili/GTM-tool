import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** The Publish page's calls (gtm/modules/content_publish/api.py), hand-typed until the generated client is regenerated on the assembled tip. None of them posts, sends or schedules. */
export type Destination = "framer" | "linkedin" | "brevo" | "youtube" | "chat" | "other";

export interface ProfileChoice {
  key: string;
  label: string;
  url: string | null;
}

export interface PackageView {
  message_text: string | null;
  captions: { label: string; text: string }[];
  link: string | null;
  how_to_share: string[];
  rows?: { label: string; value: string }[];
}

export interface FramerView {
  state: "none" | "draft" | "live";
  item_id: string | null;
  words: string | null;
  ready: boolean;
  can_put: boolean;
  again: boolean;
  ask: string;
}

export interface PublishRow {
  piece_id: string;
  title: string;
  channel: string | null;
  destination: Destination;
  state: "ready" | "staged" | "posted";
  publish_date: string | null;
  text: string;
  profile: string | null;
  profiles: ProfileChoice[];
  post_address: string | null;
  posted_at: string | null;
  posted_by: string | null;
  can_mark_posted: boolean;
  is_test?: boolean;
  note: string;
  package?: PackageView | null;
  framer?: FramerView | null;
}

const KEY = ["/api/v2/content-publish"];

export const usePublishRows = (destination: Destination | "") =>
  useQuery({
    queryKey: [...KEY, destination],
    queryFn: () => apiFetch<{ rows: PublishRow[] }>(`/api/v2/content-publish${destination ? `?destination=${destination}` : ""}`),
    retry: false, // a 403 means the page is not open to this person: said once, not retried
  });

export const useChooseProfile = () => {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ pieceId, profile }: { pieceId: string; profile: string }) => apiFetch(`/api/v2/content-publish/${pieceId}/profile`, { method: "PUT", body: JSON.stringify({ profile }) }),
    onSuccess: () => client.invalidateQueries({ queryKey: KEY }),
  });
};

export const useMarkLinkedinPosted = () => {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ pieceId, url }: { pieceId: string; url: string }) => apiFetch(`/api/v2/content-publish/${pieceId}/linkedin-posted`, { method: "POST", body: JSON.stringify({ url }) }),
    onSuccess: () => client.invalidateQueries({ queryKey: KEY }),
  });
};

/** Hand-posting, any destination: after posting it where it goes, say where (an address is required; a test address is fine). The CRM posts and sends nothing. */
export const useMarkPosted = () => {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ pieceId, url }: { pieceId: string; url: string }) => apiFetch(`/api/v2/content-publish/${pieceId}/mark-posted`, { method: "POST", body: JSON.stringify({ url }) }),
    onSuccess: () => client.invalidateQueries(),
  });
};

/** Framer: write the agent's packaged page as a DRAFT item (a second press updates the same one). Nothing goes live: a person makes it live in Framer. */
export const usePutInFramer = () => {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (pieceId: string) => apiFetch<FramerView>(`/api/v2/content-publish/${pieceId}/framer-draft`, { method: "POST", body: JSON.stringify({ confirmed: true }) }),
    onSuccess: () => client.invalidateQueries(),
  });
};
