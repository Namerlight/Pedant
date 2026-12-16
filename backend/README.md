# Pedant backend

FastAPI app. The Electron app starts it automatically
(`uv run python -X utf8 -m uvicorn main:app --port 8000` from this directory); run that command
yourself to use the API without the frontend. `-X utf8` is needed because ModernBookNLP opens
files without an encoding.

| Route | Body | Does |
| --- | --- | --- |
| `GET /health` | | Liveness check; `model_ready` and `facts_ready` indicate when ModernBookNLP and the NLI fact-checker have loaded |
| `GET /sources` | | Lists added sources (`id`, `kind`, `ref`, `title`, `status`) |
| `DELETE /sources?source_id=...` | | Removes a source along with its stored chunks and dialogue quotes |
| `POST /sources/webpage` | `{"url": "..."}` | Fetches and parses the page, embeds each paragraph, saves to LanceDB |
| `POST /sources/epub` | `{"path": "..."}` | Parses a local EPUB, labels dialogue speakers with ModernBookNLP, embeds each paragraph, saves to LanceDB |
| `POST /sources/text` | `{"path": "..."}` | Parses a local TXT or Markdown file, labels dialogue speakers with ModernBookNLP, embeds each paragraph, saves to LanceDB |
| `GET /characters?source_id=...` | | A book's speaking characters, each with up to 20 random lines of dialogue |
| `POST /dialogue/attribute` | `{"paragraphs": ["...", ...]}` | Quotes in the last paragraph with their speaker (`[{"text", "speaker", "score"}]`); earlier paragraphs are context. `null` while a book is being labelled |
| `POST /facts/check` | `{"paragraphs": ["...", ...]}` | Entity descriptions in the last paragraph that contradict ingested canon (`[{"text", "start", "end", "entity", "claim", "evidence", "source_title", "location", "score"}]`); `null` while loading or labelling a book |
| `POST /check/all` | `{"paragraphs": ["...", ...]}` | Re-checks each paragraph in order with both pipelines, using up to five preceding paragraphs as context. Returns one `{"dialogue": [...], "facts": [...]}` result per input paragraph, or `null` while models load or a book is being labelled |

All source-add routes return immediately with `status: "processing"`; the work runs in the
background and sets `status: "done"` when finished. A failure is only logged to the console,
and the source stays `processing`.

Paragraphs are embedded with `BAAI/bge-small-en-v1.5` (see `ingest.py`) and stored in
`db/data` (see `db/README.md`).

ModernBookNLP is loaded once in a background thread when the backend starts and shared by book
ingestion and live writing checks. `character_modelling/process_characters.py` owns the shared
runtime, serializes jobs, and handles editor-facing attribution. Books wait for the model,
while live checks are skipped when a book is queued or running. Runtime depends on book length
and hardware; *The Two Towers* (193,047 words) took 17 min 31 sec in ModernBookNLP on CUDA,
excluding startup and later embedding/storage. Dialogue lines go to the `quotes` table, and
speaker names to each chunk's `speakers`. Re-adding the same URL or path replaces its records
by ID. ModernBookNLP writes debug pickles to `examples/` (gitignored).

torch and transformers are pinned to ModernBookNLP's versions (CUDA 12.4 torch build).
