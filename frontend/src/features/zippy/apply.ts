/**
 * Apply a Zippy card by running the same write the page runs, so stage history,
 * alerts, timelines and permissions behave exactly as if the person had done it.
 */
import type { Card } from "@/shared/api/generated/model";
import { setDealCredit } from "@/shared/api/generated/plan/plan";
import { addProspectComment, addDealComment, moveDeal, setProspectStatus, updateDeal } from "@/shared/api/legacy";
import { addAccountNote } from "@/shared/api/legacyAccounts";
import { updateMeeting } from "@/shared/api/legacyMeetings";
import { createTask, createZippyDocument, linkDriveDocument, sendEmail, setFollowUp, type EmailSend, type TaskWrite } from "@/shared/api/legacyWork";

type Payload = Record<string, unknown>;
const str = (value: unknown) => (typeof value === "string" && value ? value : undefined);

interface Note {
  key: string;
  notes: string;
  level: number;
  current: number;
}

async function applyDeal(p: Payload) {
  const id = String(p.deal_id);
  const changes = (p.changes as Payload | undefined) ?? {};
  // The first-year ACV a stage asks for is recorded before the move, as the move dialog does: once won, the AE can't change it.
  if (typeof p.first_year_acv === "number") {
    if (typeof changes.value === "number") await updateDeal(id, { value: changes.value });
    await setDealCredit(id, { first_year_acv: p.first_year_acv });
  }
  if (p.stage) await moveDeal(id, String(p.stage), str(p.reason) ?? null, str(p.reason_detail) ?? null, { via: "zippy" });
  const notes = (p.notes as Note[] | undefined) ?? [];
  const qualification = notes.length
    ? {
        meddpicc: Object.fromEntries(notes.filter((n) => n.level > n.current).map((n) => [n.key, n.level])),
        meddpicc_details: Object.fromEntries(notes.map((n) => [n.key, { notes: n.notes, updated_at: new Date().toISOString() }])),
      }
    : null;
  const useCases = p.use_cases as string[] | null | undefined;
  if (Object.keys(changes).length || qualification || useCases) {
    await updateDeal(id, { ...changes, ...(qualification ? { qualification } : {}), ...(useCases ? { use_case: useCases } : {}) });
  }
}

async function applyNote(p: Payload) {
  const id = String(p.record_id);
  const text = String(p.text);
  if (p.record_type === "deal") return addDealComment(id, text);
  if (p.record_type === "prospect") return addProspectComment(id, text);
  return addAccountNote(id, text);
}

async function applyProspect(p: Payload) {
  const id = String(p.prospect_id);
  if (p.status) await setProspectStatus(id, String(p.status), str(p.status_reason) ?? null);
  if (p.follow_up_at) await setFollowUp(id, String(p.follow_up_at));
}

async function applyDocument(p: Payload): Promise<Payload> {
  const { deal_id: dealId, deal_name: _dealName, ...request } = p;
  const created = await createZippyDocument(request);
  if (typeof dealId === "string" && created.drive_file_id && created.drive_url) {
    await linkDriveDocument(dealId, created.drive_file_id, created.name, created.drive_url).catch(() => undefined);
  }
  return { name: created.name, drive_url: created.drive_url, url: created.url };
}

/** Runs the card's write and returns what it produced (a document's links); throws the API's error when it's refused. */
export async function applyCard(card: Card, edited?: Payload): Promise<Payload | undefined> {
  const p = { ...card.payload, ...edited };
  if (card.kind === "document") return applyDocument(p);
  if (card.kind === "task") {
    await createTask({ ...(p as unknown as TaskWrite), description: str(p.description), due_at: str(p.due_at), assigned_to_id: str(p.assigned_to_id) });
  } else if (card.kind === "deal") {
    await applyDeal(p);
  } else if (card.kind === "note") {
    await applyNote(p);
  } else if (card.kind === "email") {
    await sendEmail({ ...(p as unknown as EmailSend), cc: str(p.cc), deal_id: str(p.deal_id), contact_id: str(p.contact_id) });
  } else if (card.kind === "prospect") {
    await applyProspect(p);
  } else if (card.kind === "meeting") {
    await updateMeeting(String(p.meeting_id), { ...(p.status ? { status: String(p.status) } : {}), raw_notes: str(p.raw_notes), next_steps: str(p.next_steps) });
  } else {
    throw new Error("Zippy doesn't know how to apply this card yet.");
  }
  return undefined;
}

/** The lists and records a card changes, to refresh after it's applied. */
export function touched(card: Card): string[] {
  const common = ["/api/v2/timeline", "/api/v2/my-day", "/api/v2/tasks"];
  const by: Record<string, string[]> = {
    deal: ["/api/v2/deals", "/api/v2/analytics"],
    note: ["/api/v2/deals", "/api/v2/prospects", "/api/v2/accounts"],
    prospect: ["/api/v2/prospects"],
    meeting: ["/api/v2/meetings", "/api/v2/deals"],
    email: ["/api/v2/deals", "/api/v2/prospects"],
    document: ["/api/v2/deals"],
    task: [],
  };
  return [...common, ...(by[card.kind] ?? [])];
}
