import type { ContentPieceChange, ContentPieceDetail } from "@/shared/api/generated/model";
import { Button, Checkbox, Tag } from "@/shared/ui";
import { STATUS as CLAIM_STATUS } from "../claims/claims";
import { type ClaimStatus, useClaims } from "../claims/claimsApi";

interface LinkedClaim {
  id: string;
  competitor: string;
  claim: string;
  status: ClaimStatus;
}
// The generated piece type learns `claims` and `claim_ids` when the API client is regenerated; until then they are read and sent through these casts.
const claimsOf = (piece: ContentPieceDetail) => (piece as ContentPieceDetail & { claims?: LinkedClaim[] }).claims ?? [];
const asChange = (claimIds: string[]) => ({ claim_ids: claimIds }) as unknown as ContentPieceChange;

/** The competitor claims a comparison page uses. A claim that is waiting for approval or has expired blocks approving the page until it is removed or approved again. Read-only unless you may edit the piece. Nothing is sent. */
export function PieceClaims({ piece, busy, save }: { piece: ContentPieceDetail; busy: boolean; save: (data: ContentPieceChange) => void }) {
  const linked = claimsOf(piece);
  const shown = piece.kind === "comparison_page" || linked.length > 0;
  const approved = useClaims("approved", shown && piece.can_edit); // other kinds of piece never ask
  const chosen = new Set(linked.map((claim) => claim.id));
  const toggle = (id: string, on: boolean) => save(asChange(on ? [...chosen, id] : [...chosen].filter((x) => x !== id)));
  if (!shown) return null;

  if (!piece.can_edit) {
    return (
      <section aria-label="Competitor claims" className="flex flex-col gap-1 text-sm">
        <h3 className="text-sm font-medium">Competitor claims</h3>
        {linked.length === 0 ? <p className="text-fg-muted">No competitor claims linked.</p> : null}
        {linked.map((claim) => (
          <p key={claim.id} className="flex flex-wrap items-center gap-2">
            <span>{claim.claim}</span>
            <Tag color={CLAIM_STATUS[claim.status]?.color ?? "gray"}>{CLAIM_STATUS[claim.status]?.label ?? claim.status}</Tag>
          </p>
        ))}
      </section>
    );
  }
  const options = (approved.data ?? []).filter((claim) => claim.usable);
  return (
    <section aria-label="Competitor claims" className="flex flex-col gap-2">
      <h3 className="text-sm font-medium">Competitor claims</h3>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-sm text-fg-muted">Approved claims this page uses</legend>
        {options.length === 0 ? <p className="text-sm text-fg-muted">No approved competitor claims yet. Add and approve one under Customers › Competitor claims.</p> : null}
        {options.map((claim) => (
          <div key={claim.id} className="flex items-start gap-2 text-sm">
            <Checkbox checked={chosen.has(claim.id)} disabled={busy} label={`${claim.competitor}: ${claim.claim}`} onChange={(on) => toggle(claim.id, on)} />
            <span>
              <span className="font-medium">{claim.competitor}</span>: {claim.claim}
            </span>
          </div>
        ))}
        {linked.filter((claim) => claim.status !== "approved").map((claim) => (
          <div key={claim.id} className="flex flex-wrap items-center gap-2 text-sm">
            <p role="alert" className="text-danger">
              “{claim.claim}” is {claim.status === "expired" ? "expired" : claim.status === "retired" ? "retired" : "not approved yet"}: it blocks approval until you remove it or it is approved again.
            </p>
            <Button disabled={busy} onClick={() => toggle(claim.id, false)}>
              Remove “{claim.claim.slice(0, 40)}”
            </Button>
          </div>
        ))}
      </fieldset>
    </section>
  );
}
