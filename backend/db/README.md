# Local LanceDB

`LanceStore` persists source chunks in the `chunks` table under `backend/db/data`.
The caller supplies vectors; this module does not select or run an embedding model.

Install the database dependency into the backend environment (already listed in
`backend/pyproject.toml`, so `uv sync` covers it):

```sh
uv pip install --python backend/.venv/Scripts/python.exe -r backend/db/requirements.txt
```

Each chunk passed to `add_chunks` has this shape:

```python
{
    "id": "source-1:chunk-0",
    "source_id": "source-1",
    "source_ref": "https://example.com/book",
    "location": "Chapter 1",
    "text": "The passage text.",
    "vector": [0.1, 0.2, 0.3],
    "keywords": ["example"],
    "speakers": ["character-1"],
    "metadata": {"paragraph": 4},
}
```

`id`, `source_id`, `source_ref`, `location`, `text`, and `vector` are required.
`keywords`, `speakers`, and `metadata` default to empty values. Reusing an ID
replaces that chunk, which makes repeat ingestion idempotent.

A second `sources` table holds one record per added source, written with
`add_source({"id", "kind", "ref", "title"})`, read with `list_sources()`, and
removed (along with its `chunks` and `quotes`) via `delete_source(source_id)`.

```python
from db import LanceStore

store = LanceStore()
store.add_chunks(chunks)
matches = store.search_hybrid(
    text="What did the character say?",
    vector=query_vector,
    speaker="character-1",
    limit=5,
)
```

The store also exposes `search_vector` and `search_text`. All search methods can
filter by `source_id`, exact speaker name in `speakers`, and exact lowercased
entity name in `keywords`. Text and hybrid search create a full-text index on
`text` when first needed.
