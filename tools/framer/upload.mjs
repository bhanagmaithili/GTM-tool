// The CRM's Framer image helper (gtm/integrations/framer_media.py runs it as a child process): ONE operation, upload one image to the project's media library.
// One JSON line in on stdin ({name, content_type, data} with the bytes as base64), one JSON line out: {ok: true, result: {url}} or {ok: false, error}.
// The key and project URL come ONLY from the environment; nothing here logs or returns them. It makes no page, no item and no draft, and has no publish or deploy call.
const key = process.env.FRAMER_API_KEY || ""
const scrub = (text) => (key ? String(text).split(key).join("[key]") : String(text))
const say = (answer) => process.stdout.write(JSON.stringify(answer) + "\n")
let framer
try {
  let input = ""
  for await (const chunk of process.stdin) input += chunk
  const request = JSON.parse(input)
  const { connect } = await import("framer-api")
  framer = await connect(process.env.FRAMER_PROJECT_URL, key)
  const asset = await framer.uploadImage({ image: { bytes: new Uint8Array(Buffer.from(String(request.data), "base64")), mimeType: String(request.content_type) }, name: String(request.name) })
  say({ ok: true, result: { url: asset?.url ?? null } })
} catch (error) {
  say({ ok: false, error: scrub(error?.message || "unknown error").slice(0, 300) })
} finally {
  try {
    await Promise.race([framer?.disconnect(), new Promise((done) => setTimeout(done, 2000))])
  } catch {
    // the process ends next
  }
}
process.exit(0)
