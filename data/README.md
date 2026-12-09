# Data

The product library lives here:

```text
data/library/<book_id>/
  book.json
  raw/manifest.json
  raw/001_....txt
  profile.json
  memory/chapter_map.json
  sessions/<id>.jsonl
  knowledge/journal.jsonl
  knowledge/wiki.jsonl
  knowledge/priors.jsonl
  knowledge/probes.jsonl
  knowledge/knowledge.db
```

`data/library/` is intentionally ignored by git. Upload a book through the web
UI or call `POST /api/books`; do not hand-edit the corpus unless you also plan
to invalidate the stored citations.
