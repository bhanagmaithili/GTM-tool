// The CRM's Framer helper (gtm/integrations/framer.py runs it as a child process).
//
// One JSON line in on stdin, one JSON line out on stdout: {ok: true, result} or {ok: false, error, access}.
// The key and the project URL come ONLY from the environment (FRAMER_API_KEY, FRAMER_PROJECT_URL); nothing here logs, prints or returns them.
// Three operations, no more: collections, find_item, upsert_draft. There is deliberately NO publish and NO deploy call in this file:
// a new item is made as a draft and a person makes it live in Framer. (A test reads this file and fails if either word is ever called.)
import { pathToFileURL } from "node:url"

export const OPS = ["collections", "find_item", "upsert_draft"]
const ENTRY_TYPES = { string: "string", formattedText: "formattedText", date: "date", link: "link" } // images are added by a person in Framer
const CRM_ID = "CRM ID"
const TITLE = "Title"
const TEST_SLUG = "test-do-not-publish" // the Marketing team's own test item: never written to, never matched

const STAGE_MS = Number(process.env.FRAMER_STAGE_MS) || 20000
export const NOT_READY = "Framer's project did not become ready (Framer's side). Open the project once in Framer and try again."

// Every wait on Framer has its own limit and a name, so the card can say which step stalled.
export function within(label, promise, ms = STAGE_MS) {
  let timer
  const late = new Promise((_, reject) => {
    timer = setTimeout(() => reject(Object.assign(new Error(`Framer was connected, but ${label} took longer than ${Math.round(ms / 1000)} s.`), { stalled: true })), ms)
  })
  return Promise.race([promise, late]).finally(() => clearTimeout(timer))
}

const wanted = (list, ref) => list.find((c) => c.id === ref || c.name === ref)

async function fieldsOf(collection) {
  const fields = await within("reading a collection's fields", collection.getFields())
  return { fields, byName: new Map(fields.map((f) => [f.name, f])) }
}

function summary(item, byName) {
  const title = byName.get(TITLE)
  return { id: String(item.id), draft: Boolean(item.draft), slug: item.slug ?? null, title: title ? (item.fieldData?.[title.id]?.value ?? null) : null }
}

async function findByCrmId(collection, crmId) {
  const { byName } = await fieldsOf(collection)
  const crm = byName.get(CRM_ID)
  if (!crm) throw new Error(`The collection has no "${CRM_ID}" field.`)
  const item = (await within("reading the items", collection.getItems())).find((i) => i.fieldData?.[crm.id]?.value === crmId)
  return { item, byName }
}

export async function run(request, framer) {
  if (!OPS.includes(request.op)) throw new Error("That is not something this helper does.")
  const collections = await within("listing collections", framer.getCollections())
  if (request.op === "collections") {
    return Promise.all(
      collections.map(async (c) => {
        const { fields } = await fieldsOf(c)
        const names = fields.map((f) => f.name)
        const info = fields.map((f) => ({ name: f.name, type: String(f.type ?? "unknown"), required: f.required === true })) // what each field is, and whether Framer insists on a value (read only)
        if (c.slugFieldName && !names.includes(c.slugFieldName)) {
          names.push(c.slugFieldName) // the slug is part of the item, not a normal field
          info.push({ name: c.slugFieldName, type: "slug", required: true })
        }
        return { id: String(c.id), name: c.name, fields: names, field_info: info }
      }),
    )
  }
  const collection = wanted(collections, request.collection)
  if (!collection) throw new Error("That collection is not in the project.")
  if (request.op === "find_item") {
    const { item, byName } = await findByCrmId(collection, String(request.crm_id))
    return item ? summary(item, byName) : null
  }
  // upsert_draft: a NEW item is a draft; an item that already exists keeps the draft state it has (this never un-drafts or re-drafts a page a person has put live).
  const { item: existing, byName } = await findByCrmId(collection, String(request.crm_id))
  const given = request.fields || {}
  const fieldData = {}
  for (const [name, value] of Object.entries(given)) {
    const field = byName.get(name)
    if (name === "Slug" || value === null || value === undefined || !field || !ENTRY_TYPES[field.type]) continue
    const entry = { type: ENTRY_TYPES[field.type], value }
    if (field.type === "formattedText") entry.contentType = "html"
    fieldData[field.id] = entry
  }
  const crm = byName.get(CRM_ID)
  fieldData[crm.id] = { type: "string", value: String(request.crm_id) }
  const slug = given["Slug"]
  // The draft flag is ALWAYS sent: a missing one is read by Framer as "not a draft" and put a draft live. A new item is a draft; an existing item keeps the state it has
  // (a draft stays a draft; one a person has put live stays live: the CRM re-states what is there, it never changes it). An unknown state counts as a draft. The CRM never sets draft false on a draft.
  const draft = existing ? existing.draft !== false : true
  const change = { fieldData, ...(slug ? { slug: String(slug) } : {}), ...(existing ? { id: existing.id } : {}), draft }
  if (!existing && !slug) throw new Error("A new item needs a slug.")
  if (slug === TEST_SLUG) throw new Error("That address belongs to the Framer test item.")
  if (!existing && slug && (await within("reading the items", collection.getItems())).some((i) => i.slug === slug)) throw new Error("An item with that address already exists in Framer and was not made by the CRM, so nothing was written.")
  if (existing && existing.slug === TEST_SLUG) throw new Error("That item is the Framer test item.")
  await within("saving the draft", collection.addItems([change]), STAGE_MS * 2)
  const { item, byName: names } = await findByCrmId(collection, String(request.crm_id))
  if (!item) throw new Error("The item was sent but could not be found afterwards.")
  return summary(item, names)
}

// What Framer's own errors carry besides the message (never the key): a code, a short reference to quote to Framer, and whether trying again is expected to work.
export function details(error) {
  const out = {}
  if (error && typeof error.code === "string") out.code = error.code.slice(0, 60)
  if (error && typeof error.ref === "string") out.ref = error.ref.slice(0, 80)
  if (error && typeof error.retryable === "boolean") out.retryable = error.retryable
  return out
}

// Open the project; when Framer says a fresh try is expected to work, try once more after 3 s (the caller's limit covers both tries).
export async function openProject(connect, url, key, wait = 3000) {
  try {
    return await connect(url, key)
  } catch (error) {
    if (error?.retryable !== true) throw error
    await new Promise((done) => setTimeout(done, wait))
    return await connect(url, key)
  }
}

const ACCESS = /unauthori[sz]ed|forbidden|invalid.*(key|token)|api key|permission|401|403/i

async function main() {
  let framer
  const key = process.env.FRAMER_API_KEY || ""
  const scrub = (text) => (key ? String(text).split(key).join("[key]") : String(text))
  const say = (answer) => process.stdout.write(JSON.stringify(answer) + "\n")
  try {
    let input = ""
    for await (const chunk of process.stdin) input += chunk
    const request = JSON.parse(input)
    if (!OPS.includes(request.op)) throw new Error("That is not something this helper does.")
    const { connect } = await import("framer-api")
    const opening = openProject(connect, process.env.FRAMER_PROJECT_URL, key)
    opening.then((f) => (framer = f), () => {}) // a connection that arrives late is still closed on exit
    framer = await within("opening the project", opening, 25000).catch((error) => {
      if (error?.stalled) throw Object.assign(new Error(NOT_READY), { stalled: true })
      throw error
    })
    const answer = { ok: true, result: await run(request, framer) }
    say(answer)
    process.exit(0) // the answer is out: never wait for the connection to close (a live disconnect can hang)
  } catch (error) {
    const text = scrub(error?.message || "unknown error")
    const extra = details(error)
    if (extra.ref) extra.ref = scrub(extra.ref)
    say({ ok: false, error: text.slice(0, 300), access: error?.stalled ? false : ACCESS.test(text), ...(error?.stalled ? { stalled: true } : {}), ...extra })
  } finally {
    try {
      await Promise.race([framer?.disconnect(), new Promise((done) => setTimeout(done, 2000))])
    } catch {
      // nothing to do: the process ends next
    }
  }
  process.exit(0)
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) await main()
