import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** The site default meta description (marketing admins only: the Control panel's audits route, rev 770). A non-admin gets a 403 and the card is simply not shown. */
const URL = "/api/v2/marketing/control/audits/site-default-meta";
export const MAX_META = 500;
export const useDefaultMeta = () => useQuery({ queryKey: [URL], queryFn: () => apiFetch<{ text: string }>(URL), retry: false });
export const useSaveDefaultMeta = () => {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (text: string) => apiFetch<{ text: string }>(URL, { method: "PUT", body: JSON.stringify({ text }) }),
    onSuccess: (saved) => client.setQueryData([URL], saved),
  });
};
