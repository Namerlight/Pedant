import tempfile
import unittest

from db import LanceStore


class LanceStoreTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.store = LanceStore(self.temporary_directory.name)
        self.chunks = [
            {
                'id': 'source-a:0',
                'source_id': 'source-a',
                'source_ref': 'book.epub',
                'location': 'Chapter 1',
                'text': 'Elizabeth Bennet entered the room.',
                'vector': [1.0, 0.0, 0.0],
                'keywords': ['Elizabeth'],
                'speakers': ['elizabeth'],
                'metadata': {'paragraph': 0},
            },
            {
                'id': 'source-a:1',
                'source_id': 'source-a',
                'source_ref': 'book.epub',
                'location': 'Chapter 2',
                'text': 'Mr Darcy replied quietly.',
                'vector': [0.0, 1.0, 0.0],
                'speakers': ['darcy'],
            },
            {
                'id': 'source-b:0',
                'source_id': 'source-b',
                'source_ref': 'other.epub',
                'location': 'Chapter 1',
                'text': 'Elizabeth spoke again.',
                'vector': [0.9, 0.1, 0.0],
                'speakers': ['elizabeth'],
            },
        ]
        self.store.add_chunks(self.chunks)

    def tearDown(self):
        self.temporary_directory.cleanup()

    def test_vector_search_filters_by_source_and_speaker(self):
        results = self.store.search_vector(
            [1.0, 0.0, 0.0],
            source_id='source-a',
            speaker='elizabeth',
        )

        self.assertEqual([row['id'] for row in results], ['source-a:0'])
        self.assertEqual(results[0]['metadata'], {'paragraph': 0})

    def test_full_text_search_filters_by_speaker(self):
        results = self.store.search_text('Elizabeth', speaker='elizabeth')

        self.assertEqual(
            {row['id'] for row in results},
            {'source-a:0', 'source-b:0'},
        )

    def test_hybrid_search_returns_matching_chunk(self):
        results = self.store.search_hybrid(
            'Elizabeth entered',
            [1.0, 0.0, 0.0],
            keyword='Elizabeth',
            limit=1,
        )

        self.assertEqual(results[0]['id'], 'source-a:0')
        self.assertEqual(
            self.store.search_hybrid('Elizabeth entered', [1.0, 0.0, 0.0], keyword='Darcy'),
            [],
        )

    def test_adding_existing_id_replaces_chunk(self):
        updated = {
            **self.chunks[0],
            'text': 'A changed passage about Elizabeth.',
            'metadata': {'paragraph': 5},
        }
        self.store.add_chunks([updated])

        results = self.store.search_text('changed passage')

        self.assertEqual(len([row for row in results if row['id'] == 'source-a:0']), 1)
        row = next(row for row in results if row['id'] == 'source-a:0')
        self.assertEqual(row['metadata'], {'paragraph': 5})

    def test_sources_are_listed_and_replaced_by_id(self):
        self.assertEqual(self.store.list_sources(), [])
        source = {'id': 'book.epub', 'kind': 'epub', 'ref': 'book.epub', 'title': 'Old', 'status': 'processing'}
        self.store.add_source(source)
        self.store.add_source({**source, 'title': 'New', 'status': 'done'})

        self.assertEqual(self.store.list_sources(), [{**source, 'title': 'New', 'status': 'done'}])

    def test_quotes_are_listed_by_source(self):
        self.assertEqual(self.store.list_quotes('book.epub'), [])
        quotes = [
            {'id': f'{source}#{index}', 'source_id': source, 'character_id': '1', 'character': 'Elizabeth', 'text': 'Hello.'}
            for source in ('book.epub', 'other.epub')
            for index in range(15)
        ]
        self.store.add_quotes(quotes)

        self.assertEqual(len(self.store.list_quotes('book.epub')), 15)

    def test_quotes_are_listed_by_character_across_sources(self):
        self.store.add_quotes([
            {'id': 'source-a#0', 'source_id': 'source-a', 'character_id': '1', 'character': 'Elizabeth', 'text': 'Hello.'},
            {'id': 'source-b#0', 'source_id': 'source-b', 'character_id': '2', 'character': 'Elizabeth', 'text': 'Again.'},
            {'id': 'source-b#1', 'source_id': 'source-b', 'character_id': '3', 'character': 'Darcy', 'text': 'Good evening.'},
        ])

        self.assertCountEqual(
            [quote['text'] for quote in self.store.list_quotes_by_character('Elizabeth')],
            ['Hello.', 'Again.'],
        )
        self.assertEqual(self.store.list_quotes_by_character('Unknown'), [])

    def test_delete_source_removes_source_chunks_and_quotes(self):
        self.store.add_source({'id': 'source-a', 'kind': 'epub', 'ref': 'book.epub', 'title': 'Book A', 'status': 'done'})
        self.store.add_source({'id': 'source-b', 'kind': 'epub', 'ref': 'other.epub', 'title': 'Book B', 'status': 'done'})
        self.store.add_quotes([
            {'id': 'source-a#0', 'source_id': 'source-a', 'character_id': '1', 'character': 'Elizabeth', 'text': 'Hello.'},
            {'id': 'source-b#0', 'source_id': 'source-b', 'character_id': '1', 'character': 'Elizabeth', 'text': 'Again.'},
        ])

        self.store.delete_source('source-a')

        self.assertEqual([s['id'] for s in self.store.list_sources()], ['source-b'])
        self.assertEqual([c['id'] for c in self.store.search_vector([1.0, 0.0, 0.0])], ['source-b:0'])
        self.assertEqual(self.store.list_quotes('source-a'), [])
        self.assertEqual(len(self.store.list_quotes('source-b')), 1)


if __name__ == '__main__':
    unittest.main()
