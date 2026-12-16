"""Parse a source, label book dialogue by speaker, embed one chunk per paragraph, and save it to LanceDB.

Adding a source happens in two steps so the UI can show progress: ``start_source``
records it as ``processing`` straight away, then ``process_webpage``/``process_epub``
run in the background and mark it ``done``.
"""

import os
import random
from urllib.request import Request, urlopen

from character_modelling import process_characters
from db import LanceStore
from sources_parsing.parse_epub import EPUBParser
from sources_parsing.parse_text import TextParser
from sources_parsing.parse_webpage import WebpageParser
from utilities.embeddings import embedding_model


store = LanceStore()
browser_headers = {
    'User-Agent': (
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
        'AppleWebKit/537.36 (KHTML, like Gecko) '
        'Chrome/132.0.0.0 Safari/537.36'
    ),
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'en-US,en;q=0.9',
}


def start_source(ref: str, kind: str) -> dict[str, str]:
    """The URL or file path doubles as the source ID, so re-adding a source replaces it."""
    title = os.path.splitext(os.path.basename(ref))[0] if kind in {'epub', 'text'} else ref
    source = {'id': ref, 'kind': kind, 'ref': ref, 'title': title, 'status': 'processing'}
    store.add_source(source)
    return source


def process_webpage(url: str) -> None:
    with urlopen(Request(url, headers=browser_headers), timeout=30) as response:
        parser = WebpageParser(response.read())
    parser.get_metadata()
    parser.get_body_text()
    title = parser.title or url
    keywords = process_characters.extract_webpage_keywords(title, parser.body_text)
    if not any(source['id'] == url for source in store.list_sources()):
        return
    save_chunks(url, title, parser.body_text, [[] for _ in parser.body_text], keywords)
    store.add_source({'id': url, 'kind': 'webpage', 'ref': url, 'title': title, 'status': 'done'})


def process_epub(path: str) -> None:
    parser = EPUBParser(path)
    parser.get_metadata()
    parser.get_body_text()
    title = parser.title or os.path.splitext(os.path.basename(path))[0]
    paragraphs = [' '.join(paragraph.split()) for paragraph in parser.body_text]
    paragraphs = [paragraph for paragraph in paragraphs if paragraph]

    process_book(path, title, paragraphs, 'epub')


def process_text(path: str) -> None:
    parser = TextParser(path)
    parser.get_metadata()
    paragraphs = parser.get_body_text()
    title = parser.title or os.path.splitext(os.path.basename(path))[0]

    process_book(path, title, paragraphs, 'text')


def process_book(path: str, title: str, paragraphs: list[str], kind: str) -> None:
    # Normalized and non-empty so speaker labels line up with chunk indices.
    paragraphs = [' '.join(paragraph.split()) for paragraph in paragraphs]
    paragraphs = [paragraph for paragraph in paragraphs if paragraph]
    labeled_paragraphs = process_characters.label_book(path, paragraphs)
    if not any(source['id'] == path for source in store.list_sources()):
        return
    # Unnamed speakers can't be shown or searched by name, so they are left out.
    speakers = [
        [speaker['name'] for speaker in paragraph['speakers'] if speaker['name']]
        for paragraph in labeled_paragraphs
    ]
    keywords = [paragraph['keywords'] for paragraph in labeled_paragraphs]
    save_chunks(path, title, paragraphs, speakers, keywords)
    store.add_quotes(
        [
            {
                'id': f'{path}#{paragraph["paragraph_id"]}#{index}',
                'source_id': path,
                'character_id': quote['speaker_id'],
                'character': quote['speaker'],
                'text': quote['text'],
            }
            for paragraph in labeled_paragraphs
            for index, quote in enumerate(paragraph['quotes'])
            if quote['speaker'] and sum(char.isalpha() for char in quote['text']) >= 2
        ]
    )
    store.add_source({'id': path, 'kind': kind, 'ref': path, 'title': title, 'status': 'done'})


def save_chunks(
    ref: str,
    title: str,
    paragraphs: list[str],
    speakers: list[list[str]],
    keywords: list[list[str]] | None = None,
) -> None:
    if keywords is None:
        keywords = [[] for _ in paragraphs]
    vectors = embedding_model.encode(paragraphs, normalize_embeddings=True)
    store.add_chunks(
        [
            {
                'id': f'{ref}#{index}',
                'source_id': ref,
                'source_ref': ref,
                'location': f'paragraph {index}',
                'text': paragraph,
                'vector': vector.tolist(),
                'keywords': paragraph_keywords,
                'speakers': paragraph_speakers,
                'metadata': {'title': title},
            }
            for index, (paragraph, vector, paragraph_speakers, paragraph_keywords) in enumerate(
                zip(paragraphs, vectors, speakers, keywords)
            )
        ]
    )


def list_characters(source_id: str, max_lines: int = 20) -> list[dict]:
    """Characters with attributed dialogue, most talkative first, each with a random sample of lines."""
    lines_by_character: dict[str, list[str]] = {}
    for quote in store.list_quotes(source_id):
        lines_by_character.setdefault(quote['character'], []).append(quote['text'])
    return [
        {
            'name': name,
            'line_count': len(lines),
            'lines': random.sample(lines, min(max_lines, len(lines))),
        }
        for name, lines in sorted(lines_by_character.items(), key=lambda item: -len(item[1]))
    ]
