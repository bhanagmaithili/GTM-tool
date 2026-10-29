/**
 * Runs on LinkedIn. It reads only the page the rep is on, never searches or lists, and never clicks or sends
 * anything: a badge says whether this person or company is in the CRM and who works them, and opening it brings up
 * the popup. What it reads is what the rep can see; the panel lets them correct it before anything is saved.
 */
import type { CompanyReply, Message, PageContext, PersonReply } from "../messages";
import { BADGE_KEY } from "../session";
import { readPage } from "./linkedinPage";

const LINKEDIN_STATUS: Record<string, string> = {
  sent: "Request sent",
  inmail: "InMail sent",
  accepted: "Accepted",
  follow_up: "Following up",
  meeting_booked: "Meeting booked",
  meeting_rejected: "Meeting declined",
};

type Tone = "mine" | "taken" | "new" | "quiet";
const STYLE = `
  :host { all: initial; }
  .wrap { position: relative; display: inline-flex; }
  .open { all: unset; box-sizing: border-box; display: flex; align-items: center; gap: 8px; max-width: 320px; padding: 8px 14px 8px 10px;
    border-radius: 999px; background: #ffffff; color: #1b2430; border: 1px solid #d9dee6; box-shadow: 0 4px 16px rgba(15, 23, 42, 0.14);
    font: 500 13px/1.3 Inter, system-ui, -apple-system, sans-serif; cursor: pointer; }
  .open:hover { border-color: #9aa6b8; }
  .open:focus-visible, .close:focus-visible { outline: 2px solid #2f8a55; outline-offset: 2px; }
  .close { all: unset; position: absolute; top: -7px; right: -7px; width: 20px; height: 20px; border-radius: 999px; display: grid; place-items: center;
    background: #ffffff; color: #4b5563; border: 1px solid #d9dee6; box-shadow: 0 1px 4px rgba(15, 23, 42, 0.18); font: 600 13px/1 system-ui, sans-serif;
    cursor: pointer; opacity: 0; transition: opacity 120ms; }
  .wrap:hover .close, .close:focus-visible { opacity: 1; }
  .close:hover { color: #111827; border-color: #9aa6b8; }
  .mark { flex: none; width: 22px; height: 22px; border-radius: 6px; background: #1b2430; color: #fff; display: grid; place-items: center;
    font: 700 12px/1 Inter, system-ui, sans-serif; }
  .dot { flex: none; width: 8px; height: 8px; border-radius: 999px; }
  .mine .dot { background: #2f9e44; } .taken .dot { background: #e8590c; } .new .dot { background: #868e96; } .quiet .dot { background: #adb5bd; }
  .text { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .hint { color: #6b7685; font-weight: 400; }
  @media (prefers-color-scheme: dark) {
    .open, .close { background: #1d232c; color: #e7ebf0; border-color: #39424e; } .hint { color: #9aa6b8; }
  }
`;

let host: HTMLElement | null = null;
let button: HTMLButtonElement | null = null;

function badge(): HTMLButtonElement {
  if (button && host?.isConnected) return button;
  host = document.createElement("beacon-crm-badge");
  host.setAttribute("style", "position:fixed;right:24px;bottom:88px;z-index:2147483646;");
  const root = host.attachShadow({ mode: "open" });
  const style = document.createElement("style");
  style.textContent = STYLE;
  const wrap = document.createElement("div");
  wrap.className = "wrap";
  button = document.createElement("button");
  button.type = "button";
  button.title = "Open Beacon CRM";
  button.addEventListener("click", () => void chrome.runtime.sendMessage({ type: "open-panel" } satisfies Message));
  // Turns the badge off everywhere; "Show badge on LinkedIn" in the popup's menu brings it back.
  const close = document.createElement("button");
  close.type = "button";
  close.className = "close";
  close.textContent = "×";
  close.title = "Hide this badge. Turn it back on from the Beacon CRM menu.";
  close.setAttribute("aria-label", "Hide the Beacon CRM badge");
  close.addEventListener("click", (event) => {
    event.stopPropagation();
    void chrome.storage.local.set({ [BADGE_KEY]: false });
    hide();
  });
  wrap.append(button, close);
  root.append(style, wrap);
  document.documentElement.append(host);
  return button;
}

function show(tone: Tone, text: string, hint?: string) {
  const el = badge();
  el.className = `open ${tone}`;
  el.replaceChildren();
  const mark = document.createElement("span");
  mark.className = "mark";
  mark.textContent = "B";
  const dot = document.createElement("span");
  dot.className = "dot";
  const label = document.createElement("span");
  label.className = "text";
  label.textContent = text;
  if (hint) {
    const small = document.createElement("span");
    small.className = "hint";
    small.textContent = ` · ${hint}`;
    label.append(small);
  }
  el.append(mark, dot, label);
  el.setAttribute("aria-label", hint ? `${text}, ${hint}. Open Beacon CRM` : `${text}. Open Beacon CRM`);
}

function hide() {
  host?.remove();
  host = null;
  button = null;
}

const firstName = (name: string) => name.split(" ")[0];

function personBadge(reply: PersonReply) {
  if (!reply.ok) return reply.signedOut ? show("quiet", "Beacon CRM", "open to connect") : hide();
  const { prospect, possible, company } = reply.data;
  if (prospect) {
    const owners = [prospect.sdr, prospect.owner].filter((person) => person !== null);
    const status = LINKEDIN_STATUS[prospect.linkedin_status ?? ""] ?? "In CRM";
    if (owners.some((person) => person?.id === reply.me)) return show("mine", "Your prospect", status);
    if (owners.length) return show("taken", `${firstName(owners[0]?.name ?? "")}'s prospect`, status);
    return show("new", "In CRM, unassigned", status);
  }
  if (possible.length) return show("new", "Maybe in CRM", "check the match");
  const worker = company?.team.find((person) => person.id !== reply.me);
  if (company && worker && !company.team.some((person) => person.id === reply.me)) {
    return show("taken", `${firstName(worker.name)} works ${company.account.name}`, "not in CRM");
  }
  return show("new", "Not in CRM", "add them");
}

function companyBadge(reply: CompanyReply, context: PageContext) {
  if (!reply.ok) return reply.signedOut ? show("quiet", "Beacon CRM", "open to connect") : hide();
  const card = reply.data.company;
  if (!card) return show("new", reply.data.possible.length ? "Maybe in CRM" : "Not in CRM", context.kind === "job" ? "save the signal" : "add it");
  const owner = card.account.sdr ?? card.account.owner;
  const mine = card.team.some((person) => person.id === reply.me);
  const hint = context.kind === "job" ? "save this job as a signal" : card.deal ? card.deal.stage_label : undefined;
  if (mine) return show("mine", `Your account: ${card.account.name}`, hint);
  return show(owner ? "taken" : "new", owner ? `${firstName(owner.name)}'s account` : `${card.account.name}, unassigned`, hint);
}

let seen = "";
// On until the rep turns it off; while it's off, nothing on LinkedIn is looked up.
let enabled = true;
void chrome.storage.local.get(BADGE_KEY).then((stored) => {
  enabled = stored[BADGE_KEY] !== false;
});

async function refresh() {
  if (!enabled) return hide();
  const context = readPage();
  if (context.kind === "other") return hide();
  const key = `${context.kind}|${context.url}|${context.name ?? context.company ?? ""}`;
  if (key === seen) return;
  seen = key;
  if (context.kind === "profile") {
    // The heading arrives after the address changes; look up once the name is on the page.
    if (!context.name) return void (seen = "");
    const reply: PersonReply = await chrome.runtime.sendMessage({ type: "lookup-person", linkedin: context.url, name: context.name, company: context.company } satisfies Message);
    return personBadge(reply);
  }
  if (!context.company && !context.website) return void (seen = "");
  const reply: CompanyReply = await chrome.runtime.sendMessage({ type: "lookup-company", name: context.company, domain: context.website } satisfies Message);
  return companyBadge(reply, context);
}

chrome.runtime.onMessage.addListener((message: Message, _sender, reply) => {
  if (message.type !== "page-context") return false;
  reply(readPage());
  return false;
});

// LinkedIn changes pages without reloading, so watch the address and the heading.
window.setInterval(() => void refresh().catch(() => undefined), 1200);
chrome.storage.onChanged.addListener((changes) => {
  if (BADGE_KEY in changes) enabled = changes[BADGE_KEY].newValue !== false;
  seen = "";
});
