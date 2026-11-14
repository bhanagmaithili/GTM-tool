import type { SendRepView } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";

const words = (value: string) => value.replace(/[_-]/g, " ");
const clock = (value: string | null | undefined) => (value ? new Date(value).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : null);

/** One rep's last 24 hours (admins only): what their Watchtower says it read and posted, and what the CRM made of it, from the intake log. "n/a" is a Watchtower older than 0.4.8. */
export function LinkedInRepStats({ person }: { person: SendRepView }) {
  const last = person.last24;
  if (!last) return null;
  const ext = last.ext;
  const lastPost = clock(last.last_post_at ?? ext?.last_ok);
  const line = [
    ext ? `tracked ${ext.rows_read}` : "tracked n/a",
    ext ? `synced ${ext.posted_ok}` : "synced n/a",
    `matched ${last.matched ?? 0}`,
    `dropped ${last.dropped ?? 0}${last.top_drop ? ` (${words(last.top_drop)})` : ""}`,
    lastPost ? `last post ${lastPost}` : "no posts",
  ].join(" · ");
  return (
    <details className="text-xs text-fg-muted">
      <summary className="cursor-pointer" title={line}>
        <span className="tabular-nums">{line}</span>
      </summary>
      <ul aria-label={`Last 24 hours for ${person.user.name}`} className="mt-1 flex max-w-80 flex-col gap-0.5 break-words">
        <li>
          CRM took in {last.received ?? 0} rows: {last.matched ?? 0} matched, {last.dropped ?? 0} dropped, {last.suggested ?? 0} suggested, {last.duplicate ?? 0} duplicates.
        </li>
        <li>
          Settled: {last.settled_watchtower ?? 0} confirmed by Watchtower, {last.settled_unchecked ?? 0} on the rep&apos;s word.
        </li>
        {ext ? (
          <>
            <li>
              Watchtower tracked {ext.profile_visits} profile visits, {ext.connect_clicks} Connect clicks, {ext.pending_flips} Pending flips, {ext.rows_read} list rows, {ext.messages} messages.
            </li>
            <li>
              Posted OK {ext.posted_ok} (observed {ext.ok_observed}, sent invites {ext.ok_sweep}, connections {ext.ok_connections}, monitor {ext.ok_monitor}, diag {ext.ok_diag}).
            </li>
            <li>
              Failed: {ext.failed_requests} requests, {ext.failed_rows} rows. Dropped by Watchtower: {ext.dropped}.
            </li>
            <li>Its last good post {ext.last_ok ? formatRelative(ext.last_ok) : "never"}. Numbers sent {formatRelative(ext.reported_at)}.</li>
          </>
        ) : (
          <li>Its Watchtower is older than 0.4.8 and sends no numbers of its own.</li>
        )}
      </ul>
    </details>
  );
}
