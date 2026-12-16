"""Local LanceDB storage and retrieval for source text chunks."""

import json
import os

import lancedb
import pyarrow as pa
from lancedb.index import FTS


default_table_name = 'chunks'
sources_table_name = 'sources'
quotes_table_name = 'quotes'
default_database_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')


class LanceStore:
    """Persist chunk text, provenance, metadata and caller-supplied vectors."""

    def __init__(
        self,
        database_path: str = default_database_path,
        table_name: str = default_table_name,
    ):
        self.database = lancedb.connect(str(database_path))
        self.table_name = table_name

    def add_chunks(self, chunks: list[dict]) -> None:
        """Insert or replace chunks by ID; vector dimensions are set on first write."""
        first_vector = chunks[0]['vector']
        rows = [
            {
                'id': chunk['id'],
                'source_id': chunk['source_id'],
                'source_ref': chunk['source_ref'],
                'location': chunk['location'],
                'text': chunk['text'],
                'keywords': chunk.get('keywords', []),
                'speakers': chunk.get('speakers', []),
                'metadata': json.dumps(chunk.get('metadata', {}), ensure_ascii=False),
                'vector': chunk['vector'],
            }
            for chunk in chunks
        ]

        if self.database.table_exists([self.table_name]):
            table = self.database.open_table(self.table_name)
        else:
            schema = pa.schema(
                [
                    pa.field('id', pa.string()),
                    pa.field('source_id', pa.string()),
                    pa.field('source_ref', pa.string()),
                    pa.field('location', pa.string()),
                    pa.field('text', pa.string()),
                    pa.field('keywords', pa.list_(pa.string())),
                    pa.field('speakers', pa.list_(pa.string())),
                    pa.field('metadata', pa.string()),
                    pa.field('vector', pa.list_(pa.float32(), len(first_vector)),
                             metadata={b'description': b'embedding vector'}),
                ]
            )
            table = self.database.create_table(self.table_name, schema=schema)

        (
            table.merge_insert('id')
            .when_matched_update_all()
            .when_not_matched_insert_all()
            .execute(rows)
        )

    def add_source(self, source: dict[str, str]) -> None:
        """Insert or replace one source record ({id, kind, ref, title, status}) by ID."""
        self._upsert(sources_table_name, [source])

    def list_sources(self) -> list[dict[str, str]]:
        if not self.database.table_exists([sources_table_name]):
            return []
        return self.database.open_table(sources_table_name).to_arrow().to_pylist()

    def delete_source(self, source_id: str) -> None:
        """Remove a source and all of its chunks and dialogue quotes."""
        quoted = self._quote(source_id)
        if self.database.table_exists([sources_table_name]):
            self.database.open_table(sources_table_name).delete(f"id = '{quoted}'")
        for table_name in (self.table_name, quotes_table_name):
            if self.database.table_exists([table_name]):
                self.database.open_table(table_name).delete(f"source_id = '{quoted}'")

    def add_quotes(self, quotes: list[dict[str, str]]) -> None:
        """Insert or replace dialogue lines ({id, source_id, character_id, character, text}) by ID."""
        self._upsert(quotes_table_name, quotes)

    def list_quotes(self, source_id: str) -> list[dict[str, str]]:
        if not self.database.table_exists([quotes_table_name]):
            return []
        return (
            self.database.open_table(quotes_table_name)
            .search()
            .where(f"source_id = '{self._quote(source_id)}'")
            .limit(None)
            .to_list()
        )

    def list_quotes_by_character(self, character: str) -> list[dict[str, str]]:
        if not self.database.table_exists([quotes_table_name]):
            return []
        return (
            self.database.open_table(quotes_table_name)
            .search()
            .where(f"character = '{self._quote(character)}'")
            .limit(None)
            .to_list()
        )

    def _upsert(self, table_name: str, rows: list[dict]) -> None:
        if self.database.table_exists([table_name]):
            (
                self.database.open_table(table_name)
                .merge_insert('id')
                .when_matched_update_all()
                .when_not_matched_insert_all()
                .execute(rows)
            )
        else:
            self.database.create_table(table_name, data=rows)

    def search_vector(
        self,
        vector: list[float],
        limit: int = 10,
        source_id: str | None = None,
        speaker: str | None = None,
        keyword: str | None = None,
    ) -> list[dict]:
        """Find nearest chunks, optionally filtering by source, speaker, and keyword."""
        query = self.database.open_table(self.table_name).search(vector)
        return self._run_query(query, limit, source_id, speaker, keyword)

    def search_text(
        self,
        text: str,
        limit: int = 10,
        source_id: str | None = None,
        speaker: str | None = None,
        keyword: str | None = None,
    ) -> list[dict]:
        """Find chunks by indexed full-text search (BM25)."""
        table = self.database.open_table(self.table_name)
        self._ensure_full_text_index(table)
        query = table.search(text, query_type='fts')
        return self._run_query(query, limit, source_id, speaker, keyword)

    def search_hybrid(
        self,
        text: str,
        vector: list[float],
        limit: int = 10,
        source_id: str | None = None,
        speaker: str | None = None,
        keyword: str | None = None,
    ) -> list[dict]:
        """Combine full-text and vector results using LanceDB's hybrid reranker."""
        table = self.database.open_table(self.table_name)
        self._ensure_full_text_index(table)
        query = table.search(query_type='hybrid').vector(vector).text(text)
        return self._run_query(query, limit, source_id, speaker, keyword)

    def _ensure_full_text_index(self, table) -> None:
        if not any(
            index.index_type == 'FTS' and 'text' in index.columns
            for index in table.list_indices()
        ):
            table.create_index('text', config=FTS())

    def _run_query(
        self,
        query,
        limit: int,
        source_id: str | None,
        speaker: str | None,
        keyword: str | None = None,
    ) -> list[dict]:
        filters = []
        if source_id is not None:
            filters.append(f"source_id = '{self._quote(source_id)}'")
        if speaker is not None:
            filters.append(f"array_has(speakers, '{self._quote(speaker)}')")
        if keyword is not None:
            filters.append(f"array_has(keywords, '{self._quote(keyword)}')")
        if filters:
            query = query.where(' AND '.join(filters))

        rows = query.limit(limit).to_list()
        for row in rows:
            row['metadata'] = json.loads(row['metadata'])
        return rows

    @staticmethod
    def _quote(value: str) -> str:
        return value.replace("'", "''")
