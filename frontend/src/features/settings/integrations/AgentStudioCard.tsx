import { useQueryClient } from "@tanstack/react-query";
import { Copy, KeyRound, Plug } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import type { ConnectionView } from "@/shared/api/generated/model";
import { draftOutreachNow } from "@/shared/api/generated/outreach/outreach";
import { generateStudioToken, getGetStudioConnectionQueryKey, revokeStudioToken, saveStudioAgentAccess, testStudioConnection, useGetStudioConnection } from "@/shared/api/generated/sourcing/sourcing";
import { isApiError } from "@/shared/api/http";
import { formatDate, formatDateTime } from "@/shared/lib/format";
import { Badge, Button, Dialog, ErrorState, Input, Skeleton, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "../ui/SettingsCard";

/** What Studio answers with, and what the CRM's agent calls use. Secrets go in and never come back, except the token, once, when it's made. */
export function AgentStudioCard() {
  const queryClient = useQueryClient();
  const query = useGetStudioConnection({ query: { refetchInterval: (current) => (current.state.data?.last_test?.state === "waiting" ? 5_000 : false) } });
  const [fresh, setFresh] = useState<string | null>(null);
  const [asking, setAsking] = useState<"new" | "revoke" | null>(null);
  const [busy, setBusy] = useState(false);
  const [apiKey, setApiKey] = useState("");
  const [apiSecret, setApiSecret] = useState("");
  const [userId, setUserId] = useState<string | null>(null);
  const [draftEmail, setDraftEmail] = useState("");
  const [drafting, setDrafting] = useState<string | null>(null);
  if (query.isLoading) return <Skeleton className="h-48" />;
  if (query.error || !query.data) return <ErrorState title="The Agent Studio connection didn't load" />;
  const view = query.data;
  const saved = (next: ConnectionView) => queryClient.setQueryData(getGetStudioConnectionQueryKey(), next);
  const act = async (work: () => Promise<void>, fallback: string) => {
    setBusy(true);
    try {
      await work();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : fallback);
    } finally {
      setBusy(false);
      setAsking(null);
    }
  };
  const generate = () =>
    act(async () => {
      const made = await generateStudioToken();
      setFresh(made.token);
      saved(made.connection);
    }, "The token wasn't made");
  const revoke = () =>
    act(async () => {
      saved(await revokeStudioToken());
      toast.success("Token revoked");
    }, "The token wasn't revoked");
  const saveAgent = () =>
    act(async () => {
      saved(await saveStudioAgentAccess({ ...(apiKey.trim() ? { api_key: apiKey.trim() } : {}), ...(apiSecret.trim() ? { api_secret: apiSecret.trim() } : {}), ...(userId !== null ? { user_id: userId.trim() || null } : {}) }));
      setApiKey("");
      setApiSecret("");
      setUserId(null);
      toast.success("Saved");
    }, "That didn't save");
  const test = () =>
    act(async () => {
      saved(await testStudioConnection());
    }, "The test didn't start");
  const draftNow = () =>
    act(async () => {
      const card = await draftOutreachNow({ email: draftEmail.trim() });
      setDrafting(card.contact.name);
      setDraftEmail("");
    }, "The draft didn't start");
  const dirty = Boolean(apiKey.trim() || apiSecret.trim() || userId !== null);
  const waiting = view.last_test?.state === "waiting";
  return (
    <SettingsCard
      title="Agent Studio"
      icon={<Plug aria-hidden className="size-4 text-fg-muted" />}
      status={view.token_set ? <Badge tone="success">Token set</Badge> : <Badge tone="warning">No token</Badge>}
      description="Workflows and agents post their results back with the service token. Workflow webhooks and agent IDs are in Settings → Agents & Workflows."
      save={{ dirty, saving: busy, onSave: () => void saveAgent(), onDiscard: () => { setApiKey(""); setApiSecret(""); setUserId(null); } }} // prettier-ignore
    >
      <SettingRow
        label="Service token"
        description={view.token_set ? `Ends ${view.token_last4}. Made ${view.token_created_at ? formatDate(view.token_created_at) : ""}${view.token_created_by ? ` by ${view.token_created_by.name}` : ""}.` : "Paste it into the Beacon CRM connector in Connector Studio. Without one, every result is refused."}
      >
        <div className="flex flex-wrap gap-1.5">
          <Button size="sm" disabled={busy} onClick={() => (view.token_set ? setAsking("new") : void generate())}>
            <KeyRound aria-hidden className="size-3.5" /> {view.token_set ? "Make a new one" : "Generate service token"}
          </Button>
          {view.token_set ? (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => setAsking("revoke")}>
              Revoke
            </Button>
          ) : null}
        </div>
      </SettingRow>
      <SettingRow label="Results address" description="Where workflows and agents post back." stacked>
        <p className="text-sm break-all text-fg">{view.results_url}</p>
      </SettingRow>
      <SettingRow label="Connection test" description="Starts one small agent in Studio and waits for its answer to come back here. No contact or draft is involved." stacked>
        <div className="flex flex-col gap-1.5">
          <Button size="sm" className="self-start" disabled={busy || waiting} onClick={() => void test()}>
            {waiting ? "Waiting for the answer" : "Test the connection"}
          </Button>
          {view.last_test ? <p className={view.last_test.state === "connected" ? "text-sm break-words text-success" : view.last_test.state === "waiting" ? "text-sm break-words text-fg-muted" : "text-sm break-words text-danger"}>{view.last_test.message}</p> : null}
          <p className="text-xs text-fg-muted">{view.last_result_at ? `Last result from Studio: ${formatDateTime(view.last_result_at)}` : "No result has come back from Studio yet."}</p>
        </div>
      </SettingRow>
      <SettingRow label="Draft now" description="Starts the default campaign for one contact and writes its first draft straight away, at any hour. It lands on your own Review & send, and nothing goes without approval. Use a test contact, as they stay in the campaign until they're removed." stacked>
        <div className="flex flex-col gap-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <Input aria-label="Contact's email" type="email" autoComplete="off" className="min-w-0 flex-1 basis-56" value={draftEmail} onChange={(event) => setDraftEmail(event.target.value)} placeholder="Contact's email" />
            <Button size="sm" disabled={busy || !draftEmail.trim()} onClick={() => void draftNow()}>
              Draft now
            </Button>
          </div>
          {drafting ? (
            <p className="text-sm break-words text-fg-muted">
              Writing a draft for {drafting}. It usually takes under a minute.{" "}
              <Link to="/review-send" className="text-accent hover:underline">
                Open Review & send
              </Link>
            </p>
          ) : null}
        </div>
      </SettingRow>
      <SettingRow label="runAgent API key" description={view.agent_key_set ? "Set. Paste a new one to replace it." : "From Agent Studio's Settings → API keys."} stacked>
        <Input type="password" aria-label="runAgent API key" autoComplete="off" value={apiKey} onChange={(event) => setApiKey(event.target.value)} placeholder={view.agent_key_set ? "••••••••" : ""} />
      </SettingRow>
      <SettingRow label="runAgent API secret" description={view.agent_secret_set ? "Set. Paste a new one to replace it." : undefined} stacked>
        <Input type="password" aria-label="runAgent API secret" autoComplete="off" value={apiSecret} onChange={(event) => setApiSecret(event.target.value)} placeholder={view.agent_secret_set ? "••••••••" : ""} />
      </SettingRow>
      <SettingRow label="Studio user ID" description="Which Studio user the CRM's agent calls run as." stacked>
        <Input aria-label="Studio user ID" value={userId ?? view.agent_user_id ?? ""} onChange={(event) => setUserId(event.target.value)} />
      </SettingRow>
      <Dialog
        open={asking !== null}
        onOpenChange={(open) => !open && setAsking(null)}
        title={asking === "revoke" ? "Revoke the service token?" : "Make a new service token?"}
        footer={
          <>
            <Button variant="ghost" onClick={() => setAsking(null)}>
              Cancel
            </Button>
            <Button variant="primary" disabled={busy} onClick={() => void (asking === "revoke" ? revoke() : generate())}>
              {asking === "revoke" ? "Revoke" : "Make a new one"}
            </Button>
          </>
        }
      >
        <p className="text-sm text-fg">The current token stops working at once, so results Studio posts with it are refused until the connector has a new one.</p>
      </Dialog>
      <Dialog
        open={fresh !== null}
        onOpenChange={(open) => !open && setFresh(null)}
        title="Copy the token now"
        description="It isn't shown again. Paste it into the Beacon CRM connector in Connector Studio."
        footer={
          <Button variant="primary" onClick={() => setFresh(null)}>
            Done
          </Button>
        }
      >
        <div className="flex items-start gap-2">
          <code className="min-w-0 flex-1 rounded-md bg-surface-overlay px-2 py-1.5 text-xs break-all text-fg">{fresh}</code>
          <Button
            size="sm"
            aria-label="Copy the token"
            onClick={() => {
              void navigator.clipboard?.writeText(fresh ?? "").catch(() => undefined);
              toast.success("Token copied");
            }}
          >
            <Copy aria-hidden className="size-3.5" />
          </Button>
        </div>
      </Dialog>
    </SettingsCard>
  );
}
