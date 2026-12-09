# Architecture

Current target: a Python + React product. The Java control plane is a later
phase; the Python service already exposes a service-to-service HMAC boundary for
it.

```text
Browser / Web (React + Vite)
    │ HTTPS · SSE
    ▼
Python service (FastAPI, single process)
    ├─ Request ID / structured logging
    ├─ Optional HMAC auth for Java → Python
    ├─ Books: upload, split, chapter map, profile
    ├─ Chat: agent loop, tools, streaming, cancel, compaction
    ├─ Knowledge: journal, wiki, priors, probes, librarian, selection, eval
    └─ SQLite read model (rebuilt from JSONL)
    │
    ├── JSONL / JSON: source of truth under data/library/<book>/
    ├── Long-term original text under raw/
    └── Network: OpenAI-compatible Responses / Chat Completions
```

## Data planes

### Original text

`raw/manifest.json` + chapter files. `Book` is a read-only corpus adapter:
line-based search, chunked reads, stats, and a cached full text for quote
checks. Original text is the only evidence.

### Conversation

`SessionStore` is an append-only JSONL turn log. It stores the complete answer,
process, reasoning, usage and the resumable history. `SessionMeta` stores the
book id, title, pending ask and the corpus fingerprint at creation.

### Evidence

`JournalStore` is a per-book, append-only turn ledger. Each entry stores the
question, a bounded answer excerpt plus a session-reference for the full answer,
observed citations, the corpus fingerprint, and the corpus fingerprint at that
turn. `evidence.py` distinguishes observed spans from answer quotes.

### Knowledge

Wiki entries, reading priors and probes are append-only JSONL state machines.
`knowledge.db` is a disposable SQLite read model rebuilt from JSONL when the
source mtimes change. Writes always go through the JSONL stores.

## Chat loop

1. Load session history and state ledger.
2. Build the system prompt: fixed rules → book profile → reading prior.
3. ReAct loop: model chooses tools, Python validates and executes.
4. Tool observations are bounded; old observations are compacted. Compaction
   keeps a recent window and folds older messages into a summary plus Journal
   memory anchors.
5. Finalize: optional verifier, quote provenance check, sycophancy rewrite,
   paragraph dedupe, optional claim check.
6. Persist the turn to Session and Journal, emit SSE events.

## Knowledge flywheel

```text
Journal + original text
    → Librarian (candidate wiki / prior, source-budget aware)
    → manual wiki promotion
    → PriorSelection (baseline / active / candidates; selection + holdout)
    → active_prior.json
    → new session pins active prior
    → EvalRunner (regression gate, probe-set hash)
```

The flywheel is human-in-the-loop. Probes are maintained manually; there is no
automatic user-feedback ingestion.

## Design boundaries

- Single reader / single deployment; no multi-tenant in the Python runtime.
- SQLite is sufficient at this scale; no Redis/MQ/MySQL/Postgres dependency.
- No vector/chunk retrieval for novels; the line-aware original-text tools are
  the retrieval model.
- The Java control plane will own auth, quota, metering and SSE proxying later.
