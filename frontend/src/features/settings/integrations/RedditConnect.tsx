import { useConnectReddit } from "@/shared/api/generated/marketing-tool-connections/marketing-tool-connections";
import type { ToolConnectionView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, toast } from "@/shared/ui";

const MESSAGES: Record<string, string> = {
  connected: "Reddit is connected (read-only). Run Test connection, then decide on the switch.",
  declined: "Reddit access was not approved, so nothing changed.",
  expired: "That Reddit link expired (they last 10 minutes). Press Connect Reddit again.",
  error: "Reddit sent the browser back without what is needed, so nothing changed. Press Connect Reddit again.",
  failed: "Reddit could not be connected, and the saved login is unchanged. Check the client id, the secret and the redirect address, then try again.",
};

/** Connect Reddit: sends an admin to Reddit to approve READ-ONLY access, so nobody has to find a refresh token. Needs the client id and secret saved first. The switch stays Off. */
export function RedditConnect({ tool, outcome = new URLSearchParams(window.location.search).get("reddit") }: { tool: ToolConnectionView; outcome?: string | null }) {
  const connect = useConnectReddit();
  const saved = (name: string) => tool.fields.some((f) => f.name === name && f.saved);
  const canConnect = saved("client_id") && saved("client_secret");
  return (
    <div className="flex flex-col gap-2 border-t border-border pt-3">
      <span>
        <Button
          size="sm"
          variant="secondary"
          disabled={!canConnect || connect.isPending}
          onClick={() =>
            connect.mutate(undefined, {
              onSuccess: (r) => window.location.assign(r.url),
              onError: (e) => toast.error(isApiError(e) ? e.message : "Couldn't start the Reddit connection."),
            })
          }
        >
          {saved("refresh_token") ? "Reconnect Reddit" : "Connect Reddit"}
        </Button>
      </span>
      <p className="text-xs text-fg-muted">{canConnect ? "Reddit asks for read-only access to your ad reports. Nothing is changed or posted on Reddit." : "Save the Reddit client id and secret first, then connect."}</p>
      {outcome && MESSAGES[outcome] ? <p role="status" className="text-sm">{MESSAGES[outcome]}</p> : null}
    </div>
  );
}
