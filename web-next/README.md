# Book Friend Web (rewrite)

The reader-mode frontend rewrite. It is served by the FastAPI app at `/`; the
old frontend remains available at `/legacy/` for lab/debug views.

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
with a session; tests skip with a clear message when the local library is empty.

## Structure

- `src/runtime`: projection-driven session store + stream transport (the
  transcript/active turn/ask live here, not in `BookPage`).
- `src/features/library`: bookshelf and upload.
- `src/features/sessions`: projection-backed session sidebar and grouping.
- `src/features/chat`: chat page, composer, message rendering.
- `src/features/citations`: source drawer.
- `src/ui`: primitives/icons/error boundary.
- `src/styles`: tokens, base, layout, feature styles.
- `src/api.ts`, `src/types.ts`: typed API/SSE/projection contract.

Initial transcript comes from `GET /api/sessions/{id}/projections`; SSE is
still the transport for live deltas until the Phase 3B write-path cutover.

## Design direction

Warm paper/ink editorial UI with the restraint of a modern product page: one
primary action, a readable measure, quiet surfaces, and no generic AI-SaaS
gradients/cards. See `../docs/FRONTEND_REWRITE_BRIEF.md`.
