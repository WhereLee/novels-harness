# Book Friend Web (rewrite)

The reader-mode frontend rewrite. It is served by the FastAPI app at `/`. The
old frontend directory (`web/`) still builds and mounts at `/legacy/`, but its
chat/session/compact endpoints were removed in the cutover; only knowledge-panel
views remain usable.

## Commands

```bash
npm install
npm run dev      # http://localhost:5174, proxies /api to 127.0.0.1:8000
npm run build    # writes dist/, served by the backend
npm run lint
npm test
npm run test:e2e # Playwright smoke against 127.0.0.1:8000
```

`test:e2e` uses the installed Chrome/Edge channel instead of downloading a
browser. Override with `PLAYWRIGHT_CHANNEL=msedge` if Chrome is unavailable.
The Playwright config reuses an already-running backend; otherwise it starts
`bookfriend --host 127.0.0.1 --port 8000`. E2E needs at least one uploaded book
with a session; missing preconditions fail fast with a clear message (no skip).

## Structure

- `src/features/library`: bookshelf and upload.
- `src/features/sessions`: session sidebar and grouping.
- `src/features/chat`: chat page, composer, stream hook, message rendering.
- `src/features/citations`: source drawer.
- `src/features/harness`: harness chat page and panels (jobs/subagents).
- `src/features/models`: model selection UI.
- `src/harness`: WS mux transport, projections store, jobs/subagent APIs.
- `src/ui`: primitives/icons/error boundary.
- `src/styles`: tokens, base, layout and feature styles (incl. `harness.css`).
- `src/api.ts`, `src/types.ts`: typed HTTP API contract.

## Design direction

Warm paper/ink editorial UI with the restraint of a modern product page: one
primary action, a readable measure, quiet surfaces, and no generic AI-SaaS
gradients/cards.
