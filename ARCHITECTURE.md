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

### Navigation

`book_map.db` is a SQLite navigation model for chapters, characters and scenes,
rebuilt from `memory/*.json`. It can be built on demand from a bounded chapter
sample. It is navigation, never evidence.

### Reader memory

`readers/<reader_id>.json` stores per-reader preferences, boundaries, angles,
reading progress and open questions. It is separate from `profile.json`, which
describes the book.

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

## Corpus lifecycle

A book's original text can be replaced in place. The replacement swaps the
`raw/` directory atomically, recomputes the corpus fingerprint, resets memory
cards, deletes the stale book profile/book map, keeps sessions and reader
preferences, and archives Wiki/prior entries whose source coordinates changed.
Old Journal entries keep their old fingerprint and are skipped by Librarian.

## Chat loop

1. Load session history and state ledger.
2. Build the system prompt: fixed rules → book profile → reading prior.
3. ReAct loop: model chooses tools, Python validates and executes. The loop is
   bounded (default 12 steps / 12 tools / 180s); repeated search without a read
   disables search tools, and removed tools are rejected at execution time.
4. Tool observations are bounded; old observations are compacted. Compaction
   keeps a recent window and folds older messages into a summary plus Journal
   memory anchors.
5. Finalize: optional verifier, quote provenance check, sycophancy rewrite,
   paragraph dedupe, optional claim check. Explicit length requests are handled
   by the prompt plus one post-generation compression retry, not by truncating
   the live stream.
6. Persist the turn to Session and Journal, emit SSE events.

## Knowledge sedimentation + evaluation

```text
Journal + original text
    → Librarian (candidate wiki / prior, source-budget aware)
    → manual wiki promotion
    → optional PriorSelection (experiment; off by default)
    → EvalRunner (regression gate, probe-set hash)
```

This is **not an autonomous flywheel**. It is a human-in-the-loop curation and
regression loop. The product's default long-term memory is:

- structured book map (`book_map.db`) for navigation;
- per-reader preferences (`readers/<id>.json`);
- evidence-linked Wiki, promoted manually;
- Journal anchors for compaction.

Book-level prior selection remains an experiment behind
`BOOKFRIEND_USE_PRIOR=on`.

## Design boundaries

- Single reader / single deployment; no multi-tenant in the Python runtime.
- SQLite is sufficient at this scale; no Redis/MQ/MySQL/Postgres dependency.
- No vector/chunk retrieval for novels; the line-aware original-text tools are
  the retrieval model.
- The Java control plane will own auth, quota, metering and SSE proxying later.
