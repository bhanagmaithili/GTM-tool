# Cullinan (Beacon Studio) frontend: practices to borrow for the GTM-tool rewrite

> **Input to [PLAN.md](../PLAN.md).** Where a "for the CRM" suggestion here differs from the plan, the plan decides. For example, this note may suggest keeping Celery; the plan recommends Procrastinate, with Celery as the fallback.

_Research note, 2026-10-26. Source: `/Users/sarthak/Documents/cullinan`, read-only (branch `llmGuard`, HEAD `59cb89891`, 2026-08-18; 11 uncommitted local paths left untouched). Counts come from tracked files (`git ls-files`, `wc -l`, `grep`). Nothing was installed, built, linted or run. Paths are relative to the Cullinan root unless prefixed `bao/` (that is, `/Users/sarthak/Documents/bao`, consulted only for deployment). Line numbers refer to this checkout._

## Stack summary

Cullinan is a Yarn 4.14.1 + Turborepo 2.9 monorepo on Node 22.13.1 with seven apps and ten packages. Beacon Studio is `apps/studio`, a Next.js 16.2 App Router app written entirely in JavaScript: the repo has **zero `.ts`/`.tsx` files**. Studio styles with Tailwind 3.4 driven by nine CSS-variable tokens. It builds on Radix primitives through an in-app component kit (`components/ui`: 46 primitives plus 35 Formik field components). It uses lucide icons, SWR 2 hook factories for server state, Formik + Yup for forms, and plain React state, context and URL params for client state.

The browser only calls same-origin Next route handlers (458 `route.js` files). These read a bearer token from an httpOnly cookie and call hand-written server clients for five backends (Spyder, Matrix, Copilot, Blackbox, Heimdall). In other words, it is a backend-for-frontend (BFF) with no OpenAPI codegen, no zod and no types shared with Bao. RBAC permissions and per-org feature flags are fetched server-side in each product layout and passed to client components through a context with fail-safe boolean hooks.

Tests are Jest + Testing Library (47 files, added August 2026), three Playwright specs and 49 Storybook stories, but none of the CI in the repo actually runs. Studio ships as a Node image (`next start` on :4000) deployed by Bao's Helm chart.

**Borrow:** the factories, token-only styling, URL-as-state, fail-safe permission hooks, the global 409 conflict dialog and trace propagation.
**Avoid:** the untyped hand-written contract, warn-only lint with no CI gate, the BFF layer, and several session/CORS shortcuts.

## Practices at a glance

| Practice | Where (path) | Adopt / Adapt / Avoid | Why it matters for the CRM |
|---|---|---|---|
| Thin guarded route file that renders one `XxxClient` component | `apps/studio/app/agent-studio/tools/page.js:5-10`, `apps/studio/lib/factories/createGuardedPage.js:36-50` | Adapt | In a Vite SPA, make each route a ~10-line definition (permission check + lazy component). This stops a 4,000-line `Contacts.tsx` from owning routing, guards and UI at once. |
| One canonical CRUD feature plus a written recipe | `apps/studio/CLAUDE.md:112-118`, `apps/studio/instructions.md:326-338` | Adopt | Contacts, Accounts, Deals and Activities all copy one reference (list + drawer + schema + hooks) instead of diverging. |
| Hook factories with one return shape (`items, count, pages, isLoading, isError, mutate`) | `apps/studio/lib/factories/createListHook.js:35-85`, `createGetHook.js:29-47`, `createMutationHook.js:47-126` | Adapt | Same idea with TanStack Query `queryOptions` and a query-key factory per entity. It removes per-page fetch/loading/error boilerplate. |
| Global fetch defaults: no refetch on focus, retry only 5xx with backoff, 401 sends you to login | `apps/studio/lib/swr-config.js:15-75` | Adopt | Right defaults for an internal dashboard, kept in one place. |
| A successful mutation invalidates the entity's detail cache by key prefix | `apps/studio/lib/factories/createMutationHook.js:57,110-123` | Adapt | Use hierarchical keys (`['contacts', id]`) and `invalidateQueries` instead of string-prefix matching. |
| URL holds page, filters and the open drawer (`?id=new`, `?id=<id>`) | `apps/studio/hooks/useQueryParam.js:25-55`, `apps/studio/app/agent-studio/tools/ToolsClient.jsx:52-80` | Adopt | Shareable links to a contact or deal, a working back button, fewer `useState`s. |
| Poll async jobs with a refresh interval that stops at a terminal status | `apps/studio/hooks/useJobPoller.js:26-29` | Adopt | Fits Celery jobs (imports, enrichment, reports) without websocket infrastructure. |
| One global optimistic-concurrency dialog: the client sends a version, a 409 opens the dialog | `apps/studio/CLAUDE.md:200-227`, `apps/studio/lib/fetcher.js:59-68`, `apps/studio/lib/versionConflictBus.js:12-19` | Adapt | Reps edit the same deal. Add a `version` column in SQLModel, return 409, and handle it once in client middleware. |
| Central fetcher: errors carry `status` and the backend message; each request gets a `traceparent` | `apps/studio/lib/fetcher.js:43-133`, `apps/studio/lib/trace.js:20-22` | Adopt | Put this in the generated client's middleware for uniform errors and FastAPI/Celery trace correlation. |
| BFF: Next route handlers wrapping hand-written server clients | `apps/studio/lib/server/spyder/_fetch.js:38-67`, `apps/studio/lib/factories/createApiRoute.js:59-180` | Avoid | FastAPI already is the API. A second hand-written layer doubles the contract the CRM wants to stop hand-writing. |
| Errors expose `{message}` only; logs keep `err.message`, never error objects or tokens | `apps/studio/lib/server/spyder/_fetch.js:54-61`, `apps/studio/CLAUDE.md:172-176` | Adopt | One error envelope from FastAPI; no stack traces or tokens leak to the UI or logs. |
| Hand-written clients, JSDoc types, permission strings copied by hand from the backend | `apps/studio/lib/permissions.js:1-24`, `apps/studio/lib/server/spyder/index.js:13-367` | Avoid | Generate TS types and the client from FastAPI's OpenAPI, and export roles/permissions from the backend. |
| In-app component kit imported through barrels (`@/components/ui`, `@/components/ui/form`) | `apps/studio/components/ui/index.js:1-82`, `apps/studio/components/ui/CLAUDE.md:17-30` | Adopt (smaller) | A small kit (Button, Input, Select, Table, Drawer, Dialog, Toast, EmptyState) is what removes inline styles and per-page re-implementations. |
| CSS-variable tokens with light and dark values, read by Tailwind | `apps/studio/app/globals.css:9-31`, `apps/studio/tailwind.config.js:3,51-55` | Adapt | Map every token into the Tailwind theme (`bg-surface-raised`) instead of writing `bg-[var(--surface-raised)]` 11k times. |
| Custom ESLint rule banning hex colours in `className` | `apps/studio/eslint.config.js:26-78,103-109` | Adopt, as error | Pair it with a ban on the `style` prop. Studio has no such ban and still has 765 inline styles. |
| `cn()` (clsx + tailwind-merge) for every class composition | `apps/studio/lib/utils.js:8-10` | Adopt | Predictable `className` overrides, no string concatenation. |
| Table primitive with built-in skeleton, empty and error states, plus server pagination | `apps/studio/components/ui/Table.jsx:34-96`, `apps/studio/components/ui/CLAUDE.md:65-83` | Adapt | Lists are the CRM's core UI. Build the kit's Table on TanStack Table (sorting, column visibility) and virtualise long lists. |
| Form field wrappers bound by `name` (`FormInput`, `FormSelect`, entity selects) | `apps/studio/components/ui/form/CLAUDE.md:5-32` | Adapt | Keep the wrapper idea, but on react-hook-form with zod schemas generated from OpenAPI. |
| Route-level error, loading and not-found screens built from factories | `apps/studio/lib/factories/createRouteError.js:26-51`, `apps/studio/app/error.js:1-9` | Adopt | One consistent failure screen with retry. Add error reporting, which Studio lacks. |
| Fail-safe permission hooks (`useCrudPermissions` returns strict booleans); nav items declare `permission`/`feature` | `apps/studio/hooks/usePermissions.js:65-71,124-221`, `apps/studio/components/layout/nav/agentStudioNav.js:25-37` | Adopt | Role-gated buttons and nav from one `/me` payload. A missing permission hides the control; it never shows it. |
| Server-side permission fetch deduped per request, a `/no-access` page, refetch on focus | `apps/studio/lib/server/fetchLayoutPermissions.js:101-133,166-194`, `apps/studio/providers/PermissionsProvider.jsx:68-89` | Adapt | One `/me` query in the root route loader. Refetch on focus so role changes apply without re-login. |
| httpOnly session cookie; the browser never handles the token | `apps/studio/lib/server/heimdall.js:205-227` | Adopt (SameSite=Lax) | FastAPI can set the cookie directly, so no tokens live in JS. |
| Session shortcuts that undo the httpOnly cookie's protection | (shared privately with the Studio owners) | Avoid | The CRM keeps the token out of JavaScript and allows no credentialed cross-origin calls |
| Full page reload after switching org or environment | `apps/studio/components/navbar/OrgSwitcher.jsx:33-41`, `apps/studio/CLAUDE.md:168` | Adopt if needed | The simplest correct cache reset if the CRM ever gets workspaces. |
| Hook tests with an isolated cache and fake timers; list components tested through props | `apps/studio/hooks/api/__tests__/useWorkflowExecutions.test.js:21-59`, `apps/studio/components/workflows/__tests__/WorkflowList.noDelete.test.jsx:19-50` | Adopt (Vitest) | Cheap, fast tests for the data layer and permission-dependent UI. |
| Playwright: trace on first retry, screenshot and video on failure | `apps/studio/playwright.config.js:30-50` | Adopt | Add a real `storageState` setup with a seeded user. Studio's specs assume one that isn't configured. |
| Size and colour rules left at `warn`; CI files outside the repo-root `.github/` | `apps/studio/eslint.config.js:83-99`, `apps/studio/.github/workflows/storybook-build.yml:1-40` | Avoid | This is how the CRM reached 227 warnings: rules must be errors and CI must run them. |
| Metrics on a separate port, started from the instrumentation hook; `/healthz` answered before auth | `apps/studio/instrumentation.js:16-25`, `apps/studio/instrumentation-node.js:6-52`, `apps/studio/proxy.js:133-135` | Adapt | A static SPA only needs `/healthz` from nginx; keep metrics on FastAPI. |
| Runtime-only config: backend hosts read server-side; build once, deploy everywhere | `apps/studio/lib/server/spyder/_config.js:8`, `apps/studio/k8s/production/service.yaml:52-59` vs `Dockerfile.bar:17-23` | Adopt | With same-origin `/api` through the ingress, the SPA bakes in no hosts and one image serves staging and prod. |
| Session replay identified by email (Microsoft Clarity) | `apps/studio/providers/ClarityTracker.jsx:13-27` | Avoid | It records screens full of customer data and sends user emails to a third party. |
| Per-directory `CLAUDE.md` guides (40 files) | `apps/studio/CLAUDE.md:240-273` | Adapt | Keep one short guide plus a reference feature. Studio's guides drift (see §10). |


## 1. Stack and layout

**Stack and versions**
- **Tooling:** Yarn 4.14.1 (`package.json:19`), Turborepo `^2.9.6` (`package.json:16`, `turbo.json:1-24`), Node 22.13.1 (`.nvmrc`, `Dockerfile:1`). The root `README.md` is the unedited Turborepo starter; it describes pnpm and `docs`/`web` apps that don't exist.
- **Studio** (`apps/studio/package.json`): Next 16.2.1 (Turbopack), React declared as 19.2.4, SWR `2.x` (2.4.1 installed), Tailwind 3.4, 10 Radix packages, lucide-react, Formik 2 + Yup, TipTap 3, Monaco, `@xyflow/react`, recharts, `@tanstack/react-virtual`, next-themes, prom-client, `@microsoft/clarity`. Dev: Jest 29, Testing Library, Playwright `^1.44`, Storybook 10, ESLint 9.
- **JavaScript only:** no `.ts`/`.tsx` file is tracked anywhere (`apps/studio/CLAUDE.md:62`: "JavaScript, not TypeScript"). `typescript` is a dependency only of `apps/bar`.
- **React version skew:** root `resolutions` pin `react`/`react-dom` to `^18.3.1` (`package.json:33-36`), so `yarn.lock` and `node_modules` hold only 18.3.1 while Studio declares 19.2.4. The App Router renders with Next's vendored React (`node_modules/next/dist/compiled/react`), so Jest and Storybook test a different React than production.

**Monorepo layout and module boundaries**
- **Apps:**
  - `studio`: Next 16, Tailwind, JS.
  - `b2b`: Next 16.1 + MUI. The older dashboard that Studio code says it "mirrors".
  - `bar`: Vite 6 end-user widget (React 18 + Preact, MUI 7, Redux Toolkit, Jest + Vitest).
  - `editor` and `editor-extension`: Vite 4 + MUI.
  - `internal-bar-extension`: Vite 6.
  - `lens`: Electron 41.
- **Packages:**
  - `cui`: MUI + emotion + Formik components for b2b and the editors.
  - `gui`, `bui`, `cutils`, `cognivault`, `studio-cli`.
  - `eslint-config-custom`: eslint-config-next 13 + turbo + prettier (`packages/eslint-config-custom/index.js:1-12`).
  - `tailwind-config`, `postcss-config`.
  - An unused `tsconfig` starter; `packages/tsconfig/nextjs.json` even sets `strict: false`.
  - Studio lists `cui`, `gui` and `cutils` as dependencies but imports none of them. Its design system lives inside the app.
- **Boundaries are convention only:**
  - There are no import-boundary lint rules and no `server-only` imports (0 files).
  - A documented "barrel boundary" keeps server factories out of `lib/factories/index.js` (`apps/studio/lib/factories/index.js:1-16`, `apps/studio/docs/factories.md:9-21`).
  - Even so, the client `PermissionsProvider` imports from `lib/server/` (`apps/studio/providers/PermissionsProvider.jsx:34`).

**How features are organised**

Code is organised by layer, so one entity spans about six folders. The recipe in `apps/studio/instructions.md:326-338`:
1. `app/<studio>/<feature>/page.js` plus a nav entry.
2. `<Feature>Client.jsx`.
3. List and drawer components in `components/<feature>/`.
4. A Yup schema and `getInitialValues()` in `lib/<feature>/schema.js`.
5. `hooks/api/use<Feature>.js`.
6. BFF routes in `app/api/<feature>/`.
7. A Spyder module in `lib/server/spyder/`.

Tools is the reference (`apps/studio/app/agent-studio/tools/page.js`, `ToolsClient.jsx`). Products are separate route trees that share one pool of components and hooks.

**File sizes**

There are no `.ts`/`.tsx` files, so these figures are for `.js`/`.jsx`.
- **Studio:** 2,220 tracked files, 253,497 lines. **Median 49 lines** (p75 135, p90 279). 200 files exceed 300 lines, 73 exceed 500, and 16 exceed 1,000.
- **Per folder:**

  | Folder | Files | Median lines | p90 | Max |
  |---|---|---|---|---|
  | `app/api` | 461 | 26 | 47 | 166 |
  | other `app/` | 362 | 21 | 441 | 2,533 |
  | `components` | 797 | 119 | 356 | 2,383 |
  | `hooks/api` | 250 | 14 | 48 | 241 |
  | `lib` | 230 | 68 | 232 | 1,045 |

- **Monorepo:** 4,636 files, median 53 lines. The largest are vendored libraries in `apps/bar/libs/` (23k–35k lines) and a 16k-line icon helper duplicated in `apps/editor` and `apps/b2b`.
- **Size limits are not enforced.**
  - `max-lines: 300` (blank lines and comments skipped) covers `components/**` and `app/**`, but only as `warn` (`apps/studio/eslint.config.js:83-99`).
  - It was added on 2026-03-16 with a "flip to error" note and was still `warn` five months later.
  - No CI runs lint. About 142 of the 1,620 component/app files exceed 300 non-blank lines.

The 15 largest Studio files are below (raw `wc -l`; measured, not individually reviewed). Six of them are v1/v2 copy-paste pairs: the configuration pages differ in 17 lines and the blueprint pages in 33.

| Lines | File (under `apps/studio/`) |
|---|---|
| 2,533 | `app/implementation-studio-v2/projects/[id]/sub-projects/[subId]/configuration/[runId]/page.js` |
| 2,532 | `app/implementation-studio/projects/[id]/configuration/[runId]/page.js` |
| 2,383 | `components/knowledge-studio/MatrixGraphViz.jsx` |
| 1,868 | `components/agents/AgentBuilderChat.jsx` |
| 1,482 | `components/analytics/AnalyticsDashboardClient.jsx` |
| 1,452 | `app/implementation-studio-v2/projects/[id]/sub-projects/[subId]/blueprint/[blueprintId]/page.js` |
| 1,451 | `app/implementation-studio/projects/[id]/blueprint/[blueprintId]/page.js` |
| 1,348 | `components/knowledge-studio/OntologyGraphViz.jsx` |
| 1,144 | `app/implementation-studio-v2/projects/[id]/sessions/SessionsClient.jsx` |
| 1,110 | `app/implementation-studio/projects/[id]/sessions/SessionsClient.jsx` |
| 1,094 | `app/agent-studio/tool-sanity/ToolSanityClient.jsx` |
| 1,074 | `components/knowledge/integrations/ConnectDrawer.jsx` |
| 1,070 | `components/agent-studio/sanity/ToolSanityResultsTable.jsx` |
| 1,060 | `app/implementation-studio-v2/projects/[id]/sub-projects/[subId]/sessions/[sessionId]/page.js` |
| 1,045 | `lib/search/uiConfigTree.js` |

## 2. State

- **Server state is SWR 2.** The global config lives in `apps/studio/lib/swr-config.js:15-75` and is provided once in `apps/studio/app/layout.js:37-51`:
  - `revalidateOnFocus: false` (`:20`), revalidate on reconnect, 2 s dedupe.
  - Up to 3 retries with exponential backoff capped at 30 s, and none on 4xx (`:41-49`).
  - A 401 hard-navigates to `/login` (`:64-69`).
- **Keys are URL strings**, and the global fetcher does the rest.
  - `createListHook` builds `endpoint?page=&size=&filters=<json>` with `keepPreviousData` and returns `{[entity], [entity]ById, count, pages, isLoading, isValidating, isError, mutate}`. Passing `ids: []` nulls the key so nothing is fetched (`apps/studio/lib/factories/createListHook.js:38-62`).
  - `createGetHook` skips falsy or `'new'` ids (`createGetHook.js:30-38`).
  - 170 of the 252 files in `hooks/api` use these factories; 80 import `swr` directly. Sanctioned exceptions are listed in `apps/studio/hooks/CLAUDE.md:111-113`.
- **Invalidation is by key prefix.**
  - After a mutation, `createMutationHook` (useSWRMutation with `throwOnError`) evicts or revalidates every key that starts with the derived `/get?` endpoint (`createMutationHook.js:57,110-123`).
  - Refreshing the list is left to the caller (`onSuccess: () => mutate()`, `ToolsClient.jsx:184`).
  - The canonical page itself bypasses the factory and hand-rolls an archive `fetch` plus eviction (`ToolsClient.jsx:94-106`).
- **There are no optimistic updates:** 0 uses of `optimisticData`, `populateCache` or `rollbackOnError`.
- **Concurrency uses the documented 409 pattern** (`apps/studio/CLAUDE.md:200-227`):
  1. The client sends `__v` with each update.
  2. A stale write gets a 409.
  3. The fetcher dispatches a `beacon:versionConflict` window event (`apps/studio/lib/fetcher.js:59-68`).
  4. One `VersionConflictDialog` in the root layout offers a reload (`apps/studio/app/layout.js:45`).
- **Real-time means polling and SSE.**
  - `refreshInterval` appears in 53 files.
  - `useJobPoller` uses a function-valued interval that drops to 0 once a job is `completed` or `failed` (`apps/studio/hooks/useJobPoller.js:26-29`).
  - A test documents SWR's first-tick polling gotcha (`apps/studio/hooks/api/__tests__/useWorkflowExecutions.test.js:1-10`).
  - Four route handlers proxy SSE. For example, `apps/studio/app/api/branches/conflicts/stream/route.js:22-72` passes `req.signal` through and sets `X-Accel-Buffering: no`. Clients read the streams with `@microsoft/fetch-event-source` (5 files) or `EventSource`.
- **Client state uses no store library** (no Zustand, Redux or Jotai).
  - It is React state, 7 contexts and 3 `useReducer`s. The playground store, for example, is a context plus a reducer, with settings persisted to localStorage (`apps/studio/hooks/usePlaygroundStore.js:1-55`).
  - The URL is state too: `useQueryParam` (`apps/studio/hooks/useQueryParam.js:25-55`, 38 users) keeps the page number and the open drawer's id in the query string.

## 3. API client

- **Shape:**

  ```
  browser → same-origin /api/* (458 handlers, median 26 lines)
          → server-only clients in lib/server/{spyder,matrix,copilot,blackbox}/ and lib/server/heimdall.js
          → backends
  ```

  The Spyder client alone has 55 domain modules, aggregated in `lib/server/spyder/index.js` (814 lines).
- **Hand-written, with no runtime validation and no shared types.**
  - No codegen: none of openapi-typescript, orval or openapi-generator is present.
  - No zod: types exist only as JSDoc.
  - Bao's Matrix service has a 6,676-line OpenAPI 3.1 spec (`bao/apps/matrix/openapi.yaml:1`), yet `apps/studio/lib/server/matrix/*` is hand-written.
  - I found no spec for Spyder (koa-router + yup).
  - Permission strings "mirror" Spyder's tree by hand (`apps/studio/lib/permissions.js:1-24`).
- **One fetch wrapper per backend** (`apps/studio/lib/server/spyder/_fetch.js:38-67`):
  - Sets `Authorization` from the cookie token and forwards `traceparent` (`:17-24`).
  - Uses `cache: 'no-store'` and omits Content-Type for FormData.
  - On a non-2xx response it throws `NextResponse.json({message}, {status})`, so handlers return the backend status unchanged.
- **Route factory.** `createApiRoute` (`apps/studio/lib/factories/createApiRoute.js:59-180`) covers list, get, create, update and clone, with id validation (400) and a generic 500.
  - Only 76 of the 458 handlers use it.
  - The docs show a `spyderFn` option that the factory doesn't accept (`apps/studio/docs/factories.md:49-53`).
- **Parameter hygiene.** Query params are allowlisted before forwarding. This includes a fetch-all sentinel that maps `size=-1` to 10000 (`apps/studio/lib/server/spyder/_sanitizeParams.js:15-51`; also `createListHook.js:45-53`).
- **Client error contract.**
  - The fetcher throws an `Error` with `.status` and the backend message (`apps/studio/lib/fetcher.js:43-71`).
  - 401 is handled globally; components toast `err.message`.
  - `AsyncBoundary` standardises loading, error and empty states (`apps/studio/components/ui/loading/AsyncBoundary.jsx:30-90`), but only 2 files use it.
- **Defects:**
  - `apps/studio/lib/fetcher.js:62` logs to the console on every failed request.
  - `apps/studio/lib/factories/createMutationHook.js:77` reads `res.message` from a `Response` object, which is always undefined. As a result, the `DUPLICATE_NAME` exclusion never applies to query-style mutations.
  - 67 client files call `fetch('/api…')` directly, which bypasses tracing and 409 handling.

## 4. Components and styling

- **Kit.**
  - `apps/studio/components/ui` holds 46 primitives: Button, Input, Select, MultiSelect, Combobox, Table, Pagination, CrudPopup, Modal, Toast, Tooltip, Stepper, FilterToolbar, EmptyState and others.
  - `components/ui/form` holds 35 Formik components, including entity selects pre-wired to SWR.
  - Everything is imported through barrels (`apps/studio/components/ui/index.js:1-82`; rule at `apps/studio/instructions.md:491`).
  - Conventions: `cn()`, `sm`/`md`/`lg` sizes, `error`/`success` props, and a Storybook story for each new primitive (`apps/studio/components/ui/CLAUDE.md:17-30,131-137`).
- **Primitives and theming.**
  - Radix (47 importing files) + Tailwind.
  - Nine tokens defined in `:root` and `.dark` (`apps/studio/app/globals.css:9-31`).
  - `darkMode: 'class'` with next-themes (`apps/studio/tailwind.config.js:3`, `apps/studio/providers/ThemeProvider.jsx:7-13`).
  - Tokens are used as arbitrary values such as `bg-[var(--surface-raised)]` (11,476 occurrences).
  - Only `surface.*` is mapped into the Tailwind theme (`tailwind.config.js:51-55`), and the theme still carries legacy hex palettes (`:17-50`).
- **Hex colours are mostly kept out; inline styles are not.**
  - An inline ESLint plugin, `local/no-hardcoded-hex-color`, checks `className` strings and template literals (`apps/studio/eslint.config.js:26-78`). It runs only as `warn` (`:103-109`), and about a dozen hex hits remain.
  - 765 `style={{…}}` occurrences remain in 178 files; the duplicated configuration pages have 72 each.
  - Most of those still use tokens (`color: 'var(--accent)'`) or computed sizes. Nothing lints the `style` prop.
- **Icons.** lucide-react is the rule (545 importing files). Heroicons appear in the icon picker (4 files). Font Awesome 6.7.2 loads from cdnjs for user-configured icons (`apps/studio/app/layout.js:28-33`).
- **Tables.**
  - Studio's own `Table` takes a `columns`/`rows` API, with compound `Table.*` parts, `SortHeader`, built-in skeleton, empty and error states, and server pagination (`apps/studio/components/ui/Table.jsx:34-96`, `components/ui/CLAUDE.md:65-83`).
  - There is no TanStack Table. `@tanstack/react-virtual` is used once (`apps/studio/components/agent-studio/sanity/ToolSanityResultsTable.jsx:403-407`).
- **Forms.**
  - Formik + Yup (294 and 80 importing files respectively); no react-hook-form or zod.
  - Fields bind through `useField(name)` and set `data-highlight-key` so the command palette can deep-link to them (`apps/studio/components/ui/form/CLAUDE.md:5-32`, `apps/studio/CLAUDE.md:194-196`).
  - Editors show a toast on error instead of rethrowing (`apps/studio/docs/factories.md:77-79`).
- **Rich text and code: four editors.**
  - TipTap (`FormRichTextEditor`).
  - Jodit (3 files).
  - A custom block editor, `ContentEditor`. It still imports MUI's `ThemeProvider` (`apps/studio/components/shared/ContentEditor/FormikContentEditor.jsx:28`) despite the "No MUI" rule (`apps/studio/instructions.md:489`).
  - Monaco (`apps/studio/components/ui/CodeEditor.jsx:6`), loaded from its default CDN because no `loader.config` is set.
- **Loading and Storybook.**
  - Route transitions use `BeaconLoadingScreen`, data uses skeletons, and spinners are banned for routes (`apps/studio/CLAUDE.md:188-190`).
  - Storybook 10 runs on Vite with the a11y addon and `reactDocgen: false` to avoid EMFILE errors (`apps/studio/.storybook/main.js:8-20`). It has 49 stories.

## 5. Routing

- **Structure.** Next 16 App Router: 208 `page.js`, 19 `layout.js`, 11 `error.js`, 11 `loading.js`. Each product has its own route tree.
- **Layouts.**
  - Product layouts are async server components. Each fetches permissions and orgConfig, then wraps the page in `PermissionsProvider` + Navbar + `Sidebar variant` (`apps/studio/app/agent-studio/layout.js:10-31`).
  - A layout can switch off a whole studio by feature flag (`:13-16`).
  - `createStudioLayout` is never used. Its only importer is `app/agent-studio/layout.factory.js`, an unmigrated "drop-in replacement" file that Next ignores (`:1-13`).
- **Page guards.** The intended shape is a server `page.js` that only guards, then renders a `'use client'` component (`apps/studio/instructions.md:155-188`). In practice it is inconsistent:

  | Guard style | Pages |
  |---|---|
  | `createGuardedPage` | 33 |
  | Manual `assertPermission` | ~68 |
  | No guard call at all | 69 |

  The unguarded pages rely on layout guards (6 layouts call `assert*`) or on nothing.
- **Landing.** `/` and each studio root redirect to the first page the user can access (`apps/studio/app/page.js:16-20`, `apps/studio/app/CLAUDE.md:117-166`). Users with no access go to `/no-access` (`apps/studio/lib/server/fetchLayoutPermissions.js:173-175`).
- **Edge guard.** `apps/studio/proxy.js` is Next 16's renamed middleware. It:
  - checks that the session cookie exists, otherwise redirects to `/login?next=`;
  - keeps a list of public paths (`:29-37`);
  - answers `/healthz` (`:133-135`);
  - sets CORS headers (`:117-124`);
  - does a flag-driven invisible rewrite to the v2 tree, at the cost of one Spyder request per `/implementation-studio` hit (`:95-111,171-176`).
- **Rewrites and code splitting.** `/__orgConfig/*` is rewritten to `app/orgconfig-internal` (`apps/studio/next.config.js:24-35`). Code is split automatically per route, plus `next/dynamic` in 49 files for heavy widgets (e.g. `ToolsClient.jsx:16-19`).
- **Permission-gated UI.**
  - Nav items carry a `permission`/`feature` string or an any-of array, filtered by `useFilterSideNav` (`apps/studio/hooks/usePermissions.js:124-176`, `apps/studio/components/layout/nav/agentStudioNav.js:17-37`).
  - The same route-to-permission mapping is repeated in three places: nav configs, page guards and the `getFirst*Route` helpers.

## 6. Client-side auth

- **Session.**
  - Login is email → OTP (Heimdall) → an optional profile step. `/api/verify` sets `beaconSession` = base64(JSON `{token, profile}`) (`apps/studio/CLAUDE.md:156-168`).
  - The cookie is httpOnly with a 30-day lifetime (`apps/studio/lib/server/heimdall.js:205-227`).
  - Route handlers decode the cookie (`apps/studio/lib/server/spyder/token.js:37-57`) and forward the token. The backend does the authorising.
  - The cookie's `profile` is a login-time snapshot (`CLAUDE.md:166`).
  - On expiry, SWR sends a 401 to `/login`, and layouts redirect on 401/403 (`apps/studio/lib/server/fetchLayoutPermissions.js:181-186`).
- **RBAC.**
  - Spyder's `/core/permissions` (a nested boolean tree) and `/core/orgConfig.features` are fetched in parallel with `Promise.allSettled`. The pair is deduped per request with `React.cache` and falls back to `{}` on non-auth errors (`fetchLayoutPermissions.js:101-133`).
  - Server-side asserts redirect on failure (`apps/studio/lib/server/assertPermission.js:59-110`).
  - Client hooks return strict booleans, so a missing permission is `false` (`apps/studio/hooks/usePermissions.js:65-71,205-221`).
  - Permissions revalidate on window focus, and users who lose all access are sent to `/no-access`. The orgConfig is re-fetched on mount (`apps/studio/providers/PermissionsProvider.jsx:68-89`).
- **Feature flags.** Each org has a `features` tree with defaults in `apps/studio/lib/defaultFeatures.js:14`. Beacon staff toggle flags at `/__orgConfig/features`. Flags use the same any-of semantics as permissions.
- **Org, environment and branch switching.**
  - `/api/accounts/switch` mints a new token (impersonation via `loginAsAccount`) and rewrites the cookie (`apps/studio/app/api/accounts/switch/route.js:22-40`).
  - The client then calls `document.location.reload()` rather than `router.refresh()` (`apps/studio/components/navbar/OrgSwitcher.jsx:33-41`, `apps/studio/components/navbar/EnvToggle.jsx:18-24`).
- **Internal-only pages** are gated by the email domain stored in the cookie profile (`apps/studio/app/orgconfig-internal/layout.js:19-24`, `apps/studio/lib/internalDomains.js:8-21`).

## 7. Testing and lint

- **Unit and component tests.**
  - Jest 29 + jsdom + Testing Library via `next/jest` (`apps/studio/jest.config.js:11-34`). This was added on 2026-08-02; the config itself says "Studio had NO unit-test harness before this file" (`:4-8`).
  - 47 test files, 3,570 lines. 37 of them are in `components/workflows`.
  - Patterns worth copying:
    - An isolated SWR cache (`provider: () => new Map()`, `dedupingInterval: 0`) plus fake timers for polling hooks (`useWorkflowExecutions.test.js:21-59`).
    - Presentational lists that take data and handlers as props, so tests can assert which permission-dependent controls appear (`WorkflowList.noDelete.test.jsx:19-50`).
    - A jsdom polyfill for `crypto.randomUUID` (`apps/studio/jest.setup.js:9-13`).
- **E2E.**
  - Playwright on Chromium only. On CI it uses 1 retry and 2 workers, keeps a trace on the first retry, and saves screenshots and video on failure (`apps/studio/playwright.config.js:30-61`).
  - Three specs log in through OTP using a staging bypass code from env (`apps/studio/e2e/support/auth.js:18-47`).
  - The specs assume a `storageState` global setup that the config never defines (`apps/studio/e2e/agents/agents.spec.js:10-12`).
- **CI gates: none that work.**
  - The only workflows live in `apps/studio/.github/workflows/`, but GitHub reads workflows only from the repo-root `.github/`.
  - They also pin Node 20 and use `yarn install --frozen-lockfile`, a Yarn 1 flag, while the repo is on Node 22 and Yarn 4 (`monthly-health-report.yml:23-33`, `storybook-build.yml:20-30`).
  - They call `scripts/health-report.mjs`, which doesn't exist; `*.mjs` is gitignored at the root.
  - So nothing runs lint, Jest, Playwright or a build on PRs. `turbo.json` has no `test` task (`turbo.json:5-23`).
- **Lint.**
  - Studio's ESLint 9 flat config combines `next/core-web-vitals`, `max-lines` (warn), the hex ban (warn) and the Storybook rules (`apps/studio/eslint.config.js:80-120`).
  - The root keeps a legacy ESLint 8 `.eslintrc.js` that extends `custom`.
  - Studio contains 98 `eslint-disable` comments.
  - The shared packages lint `**/*.ts*`, which matches no files.
- **Formatting.**
  - Prettier 2.8.8 is installed, but the `format` script only targets `**/*.{ts,tsx,md}` (`package.json:8`), so no JavaScript is ever formatted.
  - Studio has no Prettier config. It uses a hand-applied "colon alignment" style instead (`apps/studio/CLAUDE.md:21-42`).
  - There are no pre-commit hooks.
- **TypeScript strictness: not applicable.** `apps/studio/jsconfig.json:1-9` only sets the `@/*` alias, and there is no `checkJs`.

## 8. Observability

- **Error boundaries.**
  - The root `error.js` and 10 per-studio `error.js` files all come from `createRouteError`. It shows the logo, the error message and a Try again button wired to `reset` (`apps/studio/lib/factories/createRouteError.js:26-51`).
  - There are also a not-found factory, `PlaygroundErrorBoundary` and `AsyncBoundary`.
  - None of these report errors anywhere.
- **Error tracking: none.** There is no Sentry or APM SDK. The k8s manifests inject an `elastic-apm-secrets` secret, but no agent is installed (`apps/studio/k8s/production/service.yaml:55-59`).
- **Tracing.**
  - The browser generates a W3C `traceparent` per request (`apps/studio/lib/trace.js:20-22`, `apps/studio/lib/fetcher.js:98-100`).
  - Route handlers forward it to the backend (`apps/studio/lib/server/spyder/_fetch.js:17-24`), so backend OpenTelemetry traces start at the user's action.
  - There are no browser-side spans.
- **Metrics.**
  - When `METRICS_ENABLED=true`, Next's `register()` hook starts prom-client default metrics on port 9091 (`apps/studio/instrumentation.js:16-25`, `apps/studio/instrumentation-node.js:6-52`).
  - Using a separate port means `/metrics` is never behind auth or on the public ingress.
  - Bao's Helm chart sets the flag and scrapes the port (`bao/infra/beacon/templates/_helpers.tpl:165-183,698-703`).
- **Analytics.** Microsoft Clarity records sessions, identifies users by email, and tags each session with the org's externalId (`apps/studio/providers/ClarityTracker.jsx:13-27`).
- **Logging.**
  - Plain `console` calls with `[area]` prefixes, under a "log the message only" rule (`apps/studio/CLAUDE.md:172-176`). 54 `console.log` calls remain.
  - Offline/online toasts come from `apps/studio/providers/NetworkStatusProvider.jsx:25-33`.

## 9. Build and deploy

- **Image** (`Dockerfile:1-38`):
  1. `turbo prune $APP --docker`.
  2. `yarn install`.
  3. `turbo run build --filter=$APP` with an 8 GB heap.
  4. A `node:22.13.1-alpine3.21` runtime stage that copies the whole pruned workspace, dev dependencies included.
  5. `CMD yarn workspace studio start` (`next start -p 4000`). The CMD is hard-coded to studio even though the file takes an `ARG APP`.

  `apps/studio/next.config.js` doesn't set `output: 'standalone'`, and `TZ` is forced to Asia/Kolkata.
- **Runtime vs build-time config.**
  - At request time Studio reads only server-side env: `SPYDER_HOST`, `MATRIX_HOST`, `COPILOT_HOST`, `BLACKBOX_HOST`, `HEIMDALL_TOKEN`, `CLARITY_PROJECT_ID` and `METRICS_*`.
  - So one image runs in every environment, with values supplied from k8s secrets through `envFrom` (`apps/studio/k8s/production/service.yaml:52-59`).
  - The exception is `NEXT_PUBLIC_BEACON_ORG_ID`. It is set at runtime (`:61-62`, with a different value in staging-1), but Next inlines `NEXT_PUBLIC_*` variables at build time, so the hard-coded fallback in `apps/studio/app/layout.js:36` likely always wins.
  - The Bar's Vite build is the opposite: it bakes API hosts in as build args (`Dockerfile.bar:17-23`), which means one image per environment.
- **Deploy.**
  - The in-repo manifests look stale. `apps/studio/k8s/{production,staging,staging-1..5}/service.yaml` are raw YAML with tcpSocket probes, a `{{docker-image}}` placeholder, and an HPA whose target still uses the deprecated `extensions/v1beta1` API (`production/service.yaml:111-124`).
  - The live path appears to be Bao's umbrella Helm chart. It deploys the `studio` image as the `dashboard` service (`bao/infra/beacon/templates/dashboard/server.yaml:20-40`, `bao/infra/beacon/values.yaml:932-940`) with:
    - port 4000 and `yarn workspace studio start`;
    - a `checksum/secret` annotation so pods restart when config changes (`bao/infra/beacon/templates/_helpers.tpl:744`);
    - metrics scraping;
    - `/healthz` for L7 load-balancer health checks (`bao/infra/beacon/values.yaml:225-227`).
  - The CI/CD that builds and pushes the images is not in Cullinan.

## 10. What NOT to copy

**Complexity a 23-user internal CRM doesn't need**
- **Next.js App Router + BFF.**
  - Studio has 458 glue handlers and five server clients because it fronts five backends and keeps the token server-side.
  - GTM-tool has one FastAPI backend, which can set the httpOnly cookie itself.
  - Keep a Vite SPA calling FastAPI on the same origin through the ingress. Server components and SSR add nothing for an internal tool behind a login.
- **The multi-product monorepo:** 7 apps, 10 packages, Turborepo, Storybook 10 and per-studio nav/layout factories. One app with one `src/` is enough.
- **Multi-tenant machinery:** per-org feature-flag trees and the `/__orgConfig` admin, staff impersonation, a live/sandbox toggle, content branches and flag-driven invisible rewrites. The CRM has one org and a handful of roles.
- **Overlapping libraries.**
  - Four editors, three icon sets and three graph/chart stacks.
  - Dependencies with zero import sites in Studio: `ajv`, `axios`, `moment`, `react-js-cron`, `react-best-gradient-color-picker`, six TipTap extensions, `@emotion/*`, `@mui/icons-material`, `gui`, `cutils`.
  - `storybook` and `vite` sit in runtime `dependencies`.
- **40 per-directory `CLAUDE.md` files.** They help AI agents, but they drift faster than the code (see below).

**Weak spots**
- **Untyped, hand-written contract.** This is exactly GTM-tool's problem today.
  - A mistyped permission leaf resolves to `undefined` through lodash `get`, and the UI silently hides the action.
  - Nav configs use bare strings instead of the constants (`agentStudioNav.js:25-37`).
- **Rules that never bite.** The `max-lines` and hex rules stayed at `warn` for five months, the CI workflows sit in a directory GitHub ignores, and no lint, test or build check gates PRs.
- **Documentation drift.**
  - `middleware.js` is documented (`apps/studio/CLAUDE.md:84`, `apps/studio/app/api/CLAUDE.md:36-40`), but the file is `proxy.js`.
  - `docs/CRUD_BEST_PRACTICES.md` (`CLAUDE.md:116`) and `scripts/health-report.mjs` (`instructions.md:32`) are referenced but don't exist.
  - The docs use `spyderFn`; the factory takes `handler`.
  - "No MUI" is the rule, yet MUI is still imported.
  - Inter is the documented font (`apps/studio/app/CLAUDE.md:113`), but Outfit is what loads (`apps/studio/app/globals.css:1`).
  - "Never fall back to /overview" is the rule, yet `tools/page.js:9` does exactly that.
- **Duplication despite the factories.**
  - The v1/v2 route trees are copies of each other (§1).
  - 15 files define their own `formatDate`, although `apps/studio/lib/utils.js:18` already exports one; 6 files define `formatBytes`.
- **Version skew.** Root `resolutions` force React 18.3.1 under a Studio that declares 19.2.4 (§1).
- **Security.** A few session and CORS shortcuts undo the httpOnly cookie's protection. There are also third-party scripts and CDNs. They're shared privately with the Studio owners and not repeated here. The CRM avoids the whole class: an httpOnly `SameSite=Lax` cookie set by FastAPI, a token never exposed to JavaScript, no credentialed cross-origin calls, no session replay and no runtime CDNs.
- **Fetch-all sentinel.** `size=10000` stands in for real search and pagination endpoints (`createListHook.js:45-53`).
