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
```

## Structure

- `src/features/library`: bookshelf and upload.
- `src/features/sessions`: session sidebar and grouping.
- `src/features/chat`: chat page, composer, stream hook, message rendering.
- `src/features/citations`: source drawer.
- `src/ui`: primitives/icons/error boundary.
- `src/styles`: tokens, base, layout, feature styles.
- `src/api.ts`, `src/types.ts`: typed API/SSE contract.

## Design direction

Warm paper/ink editorial UI with the restraint of a modern product page: one
primary action, a readable measure, quiet surfaces, and no generic AI-SaaS
gradients/cards. See `../docs/FRONTEND_REWRITE_BRIEF.md`.
