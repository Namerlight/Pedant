"""Shared ModernBookNLP runtime for book ingestion and live writing checks."""

import random
import threading

from character_modelling import dialogue_style
from character_modelling.extract_characters import (
    clean_entity_name,
    label_paragraphs,
    load_booknlp,
    run_booknlp,
)

model_ready = threading.Event()
model_lock = threading.Lock()
books_in_progress: set[str] = set()
booknlp = None
spacy_fallback = None
last_passage_key: tuple[str, ...] | None = None
last_passage_result: dict | None = None


def load() -> None:
    """Load the ModernBookNLP model once during backend startup."""
    global booknlp
    booknlp = load_booknlp(4, 6)[0]
    dialogue_style.load()
    model_ready.set()


def analyze_passage(paragraphs: list[str]) -> dict | None:
    """Run ModernBookNLP on editor paragraphs, reusing the latest run when identical."""
    global last_passage_key, last_passage_result
    if books_in_progress:
        return None
    model_ready.wait()
    key = tuple(paragraphs)
    with model_lock:
        if key == last_passage_key and last_passage_result is not None:
            return last_passage_result
        last_passage_result = run_booknlp(booknlp, paragraphs)
        last_passage_key = key
        return last_passage_result


def extract_webpage_keywords(title: str, paragraphs: list[str]) -> list[list[str]]:
    """Collect lowercased proper-noun spans per paragraph plus the cleaned page title."""
    global spacy_fallback
    if model_ready.is_set():
        nlp = booknlp.tagger.spacy_nlp
    else:
        if spacy_fallback is None:
            import spacy
            spacy_fallback = spacy.load('en_core_web_sm', disable=['ner', 'parser'])
        nlp = spacy_fallback

    title_keywords: set[str] = set()
    for separator in (' - ', ' | ', ' — ', ' – '):
        if separator in title:
            head = clean_entity_name(title.split(separator, 1)[0]).lower()
            if sum(char.isalpha() for char in head) >= 2:
                title_keywords.add(head)
    cleaned_title = clean_entity_name(title).lower()
    if sum(char.isalpha() for char in cleaned_title) >= 2:
        title_keywords.add(cleaned_title)

    results: list[list[str]] = []
    for doc in nlp.pipe(paragraphs):
        keywords = set(title_keywords)
        run_start = None
        for index, token in enumerate(doc):
            if token.pos_ == 'PROPN':
                if run_start is None:
                    run_start = index
            elif run_start is not None:
                cleaned = clean_entity_name(doc[run_start:index].text).lower()
                if sum(char.isalpha() for char in cleaned) >= 2:
                    keywords.add(cleaned)
                run_start = None
        if run_start is not None:
            cleaned = clean_entity_name(doc[run_start:].text).lower()
            if sum(char.isalpha() for char in cleaned) >= 2:
                keywords.add(cleaned)
        results.append(sorted(keywords))
    return results


def label_book(path: str, paragraphs: list[str]) -> list[dict]:
    """Label an ingested book while preventing concurrent model use."""
    books_in_progress.add(path)
    try:
        model_ready.wait()
        with model_lock:
            return label_paragraphs(booknlp, paragraphs)
    finally:
        books_in_progress.discard(path)


def attribute(paragraphs: list[str]) -> list[dict] | None:
    """Attribute quotes in editor text, skipping checks while a book is queued or running."""
    parsed = analyze_passage(paragraphs)
    if parsed is None:
        return None
    return [
        {
            'text': quote['text'],
            'speaker': quote['speaker'],
            'score': style_score(quote['speaker'], quote['text']),
        }
        for quote in parsed['labeled_paragraphs'][-1]['quotes']
    ]


def style_score(speaker: str | None, text: str) -> float | None:
    """Compare a line with up to eight stored quotes attributed to the speaker."""
    if speaker is None or not dialogue_style.is_ready():
        return None

    from ingest import store

    quotes = store.list_quotes_by_character(speaker)
    lines = [quote['text'] for quote in quotes if quote.get('text', '').strip()]
    if not lines:
        return None

    reference_lines = random.Random(speaker).sample(lines, min(8, len(lines)))
    similarity = dialogue_style.mean_similarity(text, reference_lines)
    if similarity is None:
        return None
    return max(0.0, min(1.0, similarity))
