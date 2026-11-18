// node --test tools/framer/bridge.test.mjs : the helper against a fake Framer (no network, no key).
import test from "node:test"
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { run, OPS, within, NOT_READY, details, openProject } from "./bridge.mjs"

const FIELDS = [
  ["f-title", "Title", "string"], ["f-crm", "CRM ID", "string"], ["f-body", "Body", "formattedText"], ["f-date", "Published date", "date"],
  ["f-canon", "Canonical URL", "link"], ["f-hero", "Hero image", "image"],
].map(([id, name, type]) => ({ id, name, type }))

function fake(items = []) {
  const calls = []
  const collection = {
    id: "col-1", name: "Pillar pages", slugFieldName: "Slug",
    getFields: async () => FIELDS,
    getItems: async () => items,
    addItems: async (list) => {
      calls.push(list)
      for (const change of list) {
        const found = change.id && items.find((i) => i.id === change.id)
        if (found) Object.assign(found, { slug: change.slug ?? found.slug, draft: change.draft ?? false, fieldData: { ...found.fieldData, ...change.fieldData } }) // like Framer: a missing draft flag means "not a draft"
        else items.push({ id: `new-${items.length + 1}`, draft: change.draft ?? false, slug: change.slug, fieldData: change.fieldData })
      }
    },
  }
  return { framer: { getCollections: async () => [collection] }, calls, items }
}

test("it only knows three operations", () => assert.deepEqual(OPS, ["collections", "find_item", "upsert_draft"]))

test("collections lists exact field names and the slug", async () => {
  const { framer } = fake()
  const [c] = await run({ op: "collections" }, framer)
  assert.equal(c.name, "Pillar pages")
  assert.deepEqual(c.fields, ["Title", "CRM ID", "Body", "Published date", "Canonical URL", "Hero image", "Slug"])
})

test("collections also says each field's type and whether Framer requires it, and the slug is required", async () => {
  const { framer } = fake()
  const [c] = await run({ op: "collections" }, framer)
  assert.deepEqual(c.field_info.map((f) => f.name), c.fields)
  const by = Object.fromEntries(c.field_info.map((f) => [f.name, f]))
  assert.equal(by["Body"].type, "formattedText"); assert.equal(by["Hero image"].type, "image")
  assert.equal(by["Slug"].type, "slug"); assert.equal(by["Slug"].required, true)
  assert.ok(c.field_info.every((f) => typeof f.required === "boolean" && typeof f.type === "string"))
})

test("a new item is made as a draft with typed values by field id, the images are skipped, the slug is the slug", async () => {
  const { framer, calls } = fake()
  const out = await run({ op: "upsert_draft", collection: "col-1", crm_id: "p-1", draft: true, fields: { Title: "A page", Slug: "a-page", Body: "<p>x</p>", "Published date": "2026-11-18", "Canonical URL": "https://beacon.li/learn/a-page", "Hero image": "https://x/y.png", Nonsense: "z" } }, framer)
  const change = calls[0][0]
  assert.equal(change.draft, true); assert.equal(change.slug, "a-page"); assert.equal(change.id, undefined)
  assert.deepEqual(change.fieldData["f-body"], { type: "formattedText", value: "<p>x</p>", contentType: "html" })
  assert.deepEqual(change.fieldData["f-crm"], { type: "string", value: "p-1" })
  assert.equal(change.fieldData["f-hero"], undefined); assert.equal(Object.keys(change.fieldData).length, 5)
  assert.deepEqual(out, { id: "new-1", draft: true, slug: "a-page", title: "A page" })
})

test("sending again updates the same item and never un-drafts or re-drafts it", async () => {
  const live = { id: "it-9", draft: false, slug: "a-page", fieldData: { "f-crm": { type: "string", value: "p-1" }, "f-title": { type: "string", value: "Old" } } }
  const { framer, calls, items } = fake([live])
  const out = await run({ op: "upsert_draft", collection: "col-1", crm_id: "p-1", draft: true, fields: { Title: "New", Slug: "a-page" } }, framer)
  assert.equal(items.length, 1); assert.equal(calls[0][0].id, "it-9"); assert.equal(calls[0][0].draft, false) // a live item stays live: its state is re-stated, not changed
  assert.equal(out.draft, false); assert.equal(out.title, "New")
})

test("every change carries a draft flag: new is a draft, an existing draft stays a draft, a live item stays live", async () => {
  for (const [existing, want] of [[null, true], [{ draft: true }, true], [{ draft: false }, false], [{}, true]]) {
    const item = existing && { id: "it-1", slug: "a-page", fieldData: { "f-crm": { type: "string", value: "p-1" } }, ...existing }
    const { framer, calls, items } = fake(item ? [item] : [])
    await run({ op: "upsert_draft", collection: "col-1", crm_id: "p-1", fields: { Title: "T", Slug: "a-page" } }, framer)
    assert.equal(calls[0][0].draft, want, JSON.stringify(existing))
    assert.equal(items[0].draft, want) // and Framer (which reads a missing flag as false) ends in the same state
  }
})

test("a draft is never put live by an update: sending it again leaves draft true", async () => {
  const draft = { id: "it-2", draft: true, slug: "a-page", fieldData: { "f-crm": { type: "string", value: "p-1" } } }
  const { framer, items } = fake([draft])
  for (let i = 0; i < 3; i++) await run({ op: "upsert_draft", collection: "col-1", crm_id: "p-1", fields: { Title: `v${i}`, Slug: "a-page" } }, framer)
  assert.equal(items[0].draft, true)
})

test("the only draft value the helper can send is true, or false for an item that is already live", () => {
  const code = readFileSync(new URL("./bridge.mjs", import.meta.url), "utf8").split("\n").filter((l) => !l.trim().startsWith("//")).join("\n")
  assert.equal(/draft\s*:\s*false/.test(code), false) // nothing writes draft: false by name
  assert.match(code, /existing \? existing\.draft !== false : true/) // the one place the flag is decided
})

test("find_item finds by CRM ID or says null", async () => {
  const { framer } = fake([{ id: "i1", draft: true, slug: "s", fieldData: { "f-crm": { type: "string", value: "p-2" }, "f-title": { type: "string", value: "T" } } }])
  assert.deepEqual(await run({ op: "find_item", collection: "Pillar pages", crm_id: "p-2" }, framer), { id: "i1", draft: true, slug: "s", title: "T" })
  assert.equal(await run({ op: "find_item", collection: "col-1", crm_id: "nope" }, framer), null)
})

test("it refuses anything else, an unknown collection, and a new item with no slug", async () => {
  const { framer } = fake()
  await assert.rejects(run({ op: "publish" }, framer), /not something this helper does/)
  await assert.rejects(run({ op: "find_item", collection: "zzz", crm_id: "x" }, framer), /not in the project/)
  await assert.rejects(run({ op: "upsert_draft", collection: "col-1", crm_id: "x", fields: { Title: "t" } }, framer), /needs a slug/)
})

test("the test item is never written to or matched", async () => {
  const test_item = { id: "t1", draft: true, slug: "test-do-not-publish", fieldData: { "f-title": { type: "string", value: "TEST - do not publish" } } } // no CRM ID, like the real one
  const { framer, calls } = fake([test_item])
  assert.equal(await run({ op: "find_item", collection: "col-1", crm_id: "p-1" }, framer), null) // matched by CRM ID only
  await assert.rejects(run({ op: "upsert_draft", collection: "col-1", crm_id: "p-1", fields: { Title: "x", Slug: "test-do-not-publish" } }, framer), /test item/)
  assert.equal(calls.length, 0)
})

test("a create is refused when ANY existing item already has that slug (the 70 live articles are never touched)", async () => {
  const existing = [{ id: "a1", draft: false, slug: "an-old-article", fieldData: { "f-title": { type: "string", value: "Old" } } }]
  const { framer, calls } = fake(existing)
  await assert.rejects(run({ op: "upsert_draft", collection: "col-1", crm_id: "p-9", fields: { Title: "New", Slug: "an-old-article" } }, framer), /already exists in Framer and was not made by the CRM/)
  assert.equal(calls.length, 0); assert.equal(existing.length, 1)
  await run({ op: "upsert_draft", collection: "col-1", crm_id: "p-9", fields: { Title: "New", Slug: "a-new-one" } }, framer)
  assert.equal(calls.length, 1)
})

test("this file never calls publish or deploy", () => {
  const code = readFileSync(new URL("./bridge.mjs", import.meta.url), "utf8").split("\n").filter((l) => !l.trim().startsWith("//")).join("\n")
  assert.doesNotMatch(code, /\.(publish|deploy)\s*\(/)
  assert.doesNotMatch(code, /createManagedCollection|removeItems|\.remove\s*\(/)
})

test("a stalled step is named in the error and does not hang", async () => {
  const never = new Promise(() => {})
  await assert.rejects(() => within("listing collections", never, 50), /Framer was connected, but listing collections took longer than 0 s/)
})

test("the not-ready sentence tells a person what to do", () => assert.match(NOT_READY, /Open the project once in Framer and try again/))

test("Framer's own error keeps its code, ref and retryable flag, and nothing else", () => {
  const error = Object.assign(new Error("Server error: Vekter not ready"), { code: "INTERNAL", ref: "abc123", retryable: true, recentMethods: ["x"], secret: "k" })
  assert.deepEqual(details(error), { code: "INTERNAL", ref: "abc123", retryable: true })
  assert.deepEqual(details(new Error("plain")), {})
})

test("a retryable connect failure is tried once more, a plain one is not", async () => {
  let calls = 0
  const flaky = async () => (++calls === 1 ? Promise.reject(Object.assign(new Error("again"), { retryable: true })) : { ok: 1 })
  assert.deepEqual(await openProject(flaky, "u", "k", 1), { ok: 1 })
  assert.equal(calls, 2)
  calls = 0
  const plain = async () => (calls++, Promise.reject(new Error("no")))
  await assert.rejects(() => openProject(plain, "u", "k", 1), /no/)
  assert.equal(calls, 1)
  calls = 0
  const always = async () => (calls++, Promise.reject(Object.assign(new Error("x"), { retryable: true })))
  await assert.rejects(() => openProject(always, "u", "k", 1), /x/)
  assert.equal(calls, 2)
})
