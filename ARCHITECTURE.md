# Architecture

Two lines live in one repo: a Python agent service with a React reader, and a
Java enterprise platform (`platform/`, merged on main) that owns auth, tenancy,
billing-domain services and the gateway. Cross-language traffic uses a
service-to-service HMAC boundary (C0) plus JWT at the gateway.

```text
Browser / Web (React + Vite)
    │ HTTPS · WS mux (/api/remote.mux)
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
line-based search, chunked reads and stats. Original text is the only evidence.
(`Book.full_text()` currently has no callers.)

### Navigation

`book_map.db` is a SQLite navigation model for chapters, characters and scenes,
rebuilt from `memory/*.json`. It can be built on demand from a bounded chapter
sample. It is navigation, never evidence.

### Reader memory

`readers/<reader_id>.json` stores per-reader preferences, boundaries, angles,
reading progress and open questions. It is separate from `profile.json`, which
describes the book.

### Conversation

Sessions are append-only JSONL written to `data/harness/sessions` via the
harness `Session` layer; header metadata carries `bookId/title/corpusFingerprint`.
Pending ask state is derived from `ask/request` / `ask/resolved` events, not a
separate meta record (the old `SessionStore`/`SessionMeta` classes no longer exist).

### Evidence

`JournalStore` is a per-book, append-only turn ledger. Each entry stores the
question, a bounded answer excerpt plus a session-reference for the full answer,
observed citations and the `corpus_fingerprint`. `evidence.py` distinguishes
observed spans from answer quotes.

### Knowledge

Wiki entries, reading priors and probes are append-only JSONL state machines.
`knowledge.db` is a disposable SQLite read model rebuilt from JSONL when the
source mtimes change. Writes always go through the JSONL stores.

## Corpus lifecycle

A book's original text can be replaced in place. The replacement swaps the
`raw/` directory atomically, recomputes the corpus fingerprint, resets memory
cards, deletes the stale book profile/book map, keeps sessions and reader
preferences, and archives all non-archived Wiki/prior entries on a fingerprint
change (not only coordinate-matched ones). Old Journal entries keep their old
fingerprint and are skipped by Librarian.

## Chat loop

1. Load session history and state ledger.
2. Build the system prompt: fixed rules → book profile → reader preferences →
   reading prior → per-book Wiki page list.
3. ReAct loop: model chooses tools, Python validates and executes. The loop is
   bounded by a turn time budget (`turn_time_budget_s`, default 180s), token
   budgets and `max_parallel_tools` (10); there is no fixed step/tool-count cap
   and no repeated-search kill switch in the current code.
4. Tool observations are bounded; old observations are compacted. Compaction
   keeps a recent window and folds older messages into a summary plus Journal
   memory anchors.
5. Finalize: citations policy plus ask events. There is no verifier,
   sycophancy rewrite, paragraph dedupe or claim-check implementation in the
   current code path.
6. Persist the turn to Session and Journal, stream events over WS mux.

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

- Single reader / single deployment; multi-tenancy lives in the Java platform,
  not the Python runtime.
- The Python runtime's only store is SQLite (no Redis/MQ/MySQL in Python);
  the Java platform uses MySQL, Redis and Kafka.
- No vector/chunk retrieval for novels; the line-aware original-text tools are
  the retrieval model.
- The Java platform (merged on main) owns auth, tenancy and billing-domain
  services; gateway quota reserve→usage→settlement wiring (F09/F10) is still
  open (G1/H4). Browser transport is WS mux, not SSE proxying.
