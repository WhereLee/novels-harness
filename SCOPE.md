# Scope

Project: Book Friend / 私人书房 — a close-reading companion for your uploaded
novel library (multiple books, one active conversation per book at a time).

## Priorities

1. Quality: answers grounded in the uploaded original text, with visible quotes
   and honest uncertainty.
2. Performance: bounded agent loops, cached corpus/session reads, no redundant
   entry points.
3. Cost: avoid unnecessary model calls and duplicate context.

## Target user

A reader who has finished (or is deep into) a novel and wants to discuss a
person, a scene, a line, or an interpretation — not a one-glance summary.
Spoilers are allowed by default; “no spoilers” is an opt-in reader preference,
not a product-wide mode.

## MVP scope

- Multi-book library with per-book workspaces (shelf UI); upload `.txt` / `.md`.
- Chapter split, chapter map, optional reading profile.
- Chat with original-text tools, streaming, citations, ask-user, web-search
  fallback, and an optional research subagent (off by default).
- Session resume, cancellation, context compaction.
- Per-book Journal → candidate Wiki / prior → manual promotion; optional
  probe-based strategy experiments and regression evaluation.
- Structured book map (`book_map.db`) for chapter/character/scene navigation.
- Per-reader preferences separate from the book profile.
- Knowledge dashboard and SQLite read models.

## Non-goals for the current Python phase

- Multi-tenant auth, quota, billing, ledger — these now live in the Java
  platform (`platform/`, merged on main); the gateway quota reserve→usage→
  settlement loop (F09/F10) is still open, tracked under G1/H4.
- EPUB, OCR, multi-book cross-discussion.
- Vector/chunk retrieval of novel text.
- Autonomous learning from user feedback (probes are manual for now).
- Model fine-tuning.

## Near-term engineering boundaries

- Single-process Python service; in-memory job/session locks are acceptable.
- JSONL is the source of truth; SQLite is a rebuildable read model.
- The Python runtime has no Redis/MQ/MySQL dependency (the Java platform does).
- The only product entry point is `bookfriend` / `python -m bookfriend`.
