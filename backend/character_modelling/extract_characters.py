import os
import sys
import csv
import json
import tempfile
from collections import Counter

backend_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, backend_root)

from sources_parsing.parse_epub import EPUBParser

example_epub_path = os.path.join('D:\\', 'Files', 'Books', 'Rick Riordan', 'Percy Jackson 1 - The Lightning Thief - Riordan_ Rick.epub')


def load_example_epub_paragraphs() -> list[str]:
    """
    Extract the example EPUB using the project's existing parser.

    Returns:
        A list of paragraphs extracted from the example EPUB.
    """
    parser = EPUBParser(example_epub_path)
    parser.get_body_text()
    return parser.body_text


def split_paragraphs(text: str) -> list[str]:
    """
    Splits text into paragraphs and cleans it.

    Args:
        text: Input text. This will be the whole book.

    Returns:
        A list of paragraphs, where each paragraph is a string.
    """
    paragraphs = []
    current_lines = []
    for line in text.splitlines():
        line = ' '.join(line.split())
        if line:
            current_lines.append(line)
        elif current_lines:
            paragraphs.append(' '.join(current_lines))
            current_lines = []
    if current_lines:
        paragraphs.append(' '.join(current_lines))
    return paragraphs


def combine_paragraphs(paragraphs: list[str]) -> tuple[str, list[dict]]:
    """
    Join paragraphs with ModernBookNLP's separator and record their spans.

    Args:
        paragraphs: A list of non-empty paragraphs.

    Returns:
        A tuple containing the combined text and a list of spans for each paragraph.
    """
    text = '\n\n'.join(paragraphs)
    spans = []
    start = 0
    for paragraph_id, paragraph in enumerate(paragraphs):
        end = start + len(paragraph)
        spans.append(
            {
                'paragraph_id': paragraph_id,
                'start': start,
                'end': end,
                'text': paragraph,
            }
        )
        start = end + 2
    return text, spans

def load_booknlp(batch_size: int, threads: int):
    """
    Initialize ModernBookNLP's entity, quote-attribution and coreference pipeline.

    Args:
        batch_size: The batch size for quote attribution.
        threads: The number of threads to use.

    Returns:
        A tuple containing the initialized EnglishBookNLP instance and the torch module.
    """
    import torch
    from booknlp.english.english_booknlp import EnglishBookNLP

    torch.set_num_threads(threads)
    model_path = os.path.join(os.path.expanduser('~'), 'booknlp_models', '').replace(os.sep, '/')
    model_params = {
        'pipeline': 'entity,quote,coref',
        'model': 'big',
        'modern_qa': True,
        'direct_qa': False,
        'model_path': model_path,
    }

    original_load_state_dict = torch.nn.Module.load_state_dict

    def load_state_dict(module, state_dict, *args, **kwargs):
        state_dict.pop('bert.embeddings.position_ids', None)
        return original_load_state_dict(module, state_dict, *args, **kwargs)

    torch.nn.Module.load_state_dict = load_state_dict
    try:
        booknlp = EnglishBookNLP(model_params)
    finally:
        torch.nn.Module.load_state_dict = original_load_state_dict

    booknlp.quote_attrib.batch_size = batch_size
    return booknlp, torch

def read_character_names(output_dir: str, book_id: str) -> dict[str, str]:
    """
    Use the character summary names, falling back to person entity mentions.

    Args:
        output_dir: The directory where ModernBookNLP outputs its files.
        book_id: The identifier for the book being processed.

    Returns:
        A dictionary mapping character IDs to their resolved names.
    """
    names = {}
    book_file = os.path.join(output_dir, f'{book_id}.book')
    with open(book_file, encoding='utf-8') as file:
        book_data = json.load(file)

    for character in book_data['characters']:
        mentions = character['mentions']['proper'] or character['mentions']['common']
        if mentions:
            names[str(character['id'])] = mentions[0]['n']

    mention_names: dict[str, Counter] = {}
    entity_file = os.path.join(output_dir, f'{book_id}.entities')

    with open(entity_file, encoding='utf-8', newline='') as file:
        for entity in csv.DictReader(file, delimiter='\t', quoting=csv.QUOTE_NONE):
            if entity['cat'] != 'PER' or entity['prop'] == 'PRON':
                continue
            mention_names.setdefault(entity['COREF'], Counter())[entity['text']] += (
                2 if entity['prop'] == 'PROP' else 1
            )

    for character_id, counts in mention_names.items():
        names.setdefault(character_id, counts.most_common(1)[0][0])

    return names


def clean_entity_name(value: str) -> str:
    text = ' '.join(value.split()).strip('.,;:!?()"“”\'’')
    lower = text.lower()
    for prefix in ('the ', 'a ', 'an '):
        if lower.startswith(prefix):
            text = text[len(prefix):]
            break
    for suffix in ("'s", '’s', "'", '’'):
        if text.endswith(suffix):
            text = text[:-len(suffix)]
            break
    return text.strip('.,;:!?()"“” ')


def read_entities(output_dir: str, book_id: str) -> tuple[list[dict], dict[str, list[str]]]:
    """Read BookNLP entity mentions and top proper-name aliases per coreference cluster."""
    entity_file = os.path.join(output_dir, f'{book_id}.entities')
    with open(entity_file, encoding='utf-8', newline='') as file:
        entities = list(csv.DictReader(file, delimiter='\t', quoting=csv.QUOTE_NONE))

    proper_counts: dict[str, Counter] = {}
    for entity in entities:
        if entity['prop'] != 'PROP':
            continue
        cleaned = clean_entity_name(entity['text'])
        if sum(char.isalpha() for char in cleaned) >= 2:
            proper_counts.setdefault(entity['COREF'], Counter())[cleaned] += 1

    proper_names = {
        coref_id: [name for name, _ in counts.most_common(3)]
        for coref_id, counts in proper_counts.items()
    }
    return entities, proper_names


def build_paragraph_labels(text: str, paragraph_spans: list[dict], output_dir: str, book_id: str) -> list[dict]:
    """
    Finds the quotes, speakers, and resolved entity keywords for each paragraph.

    Args:
        text: The combined text of the book.
        paragraph_spans: A list of dicts with the start and end positions of each paragraph.
        output_dir: The directory where ModernBookNLP outputs its files.
        book_id: The identifier for the book being processed.

    Returns:
        A list of dicts containing quote spans, resolved speaker IDs, and keywords per paragraph.
    """
    token_file = os.path.join(output_dir, f'{book_id}.tokens')
    quote_file = os.path.join(output_dir, f'{book_id}.quotes')
    with open(token_file, encoding='utf-8', newline='') as file:
        tokens = list(csv.DictReader(file, delimiter='\t', quoting=csv.QUOTE_NONE))
    with open(quote_file, encoding='utf-8', newline='') as file:
        quotes = list(csv.DictReader(file, delimiter='\t', quoting=csv.QUOTE_NONE))
    names = read_character_names(output_dir, book_id)
    entities, proper_names = read_entities(output_dir, book_id)

    token_by_id = {}
    token_paragraph = {}
    span_index = 0
    for token in tokens:
        token_id = int(token['token_ID_within_document'])
        onset = int(token['byte_onset'])
        while span_index + 1 < len(paragraph_spans) and onset >= paragraph_spans[span_index]['end']:
            span_index += 1
        token_by_id[token_id] = token
        token_paragraph[token_id] = span_index

    paragraph_keywords: list[set[str]] = [set() for _ in paragraph_spans]
    for entity in entities:
        paragraph_index = token_paragraph.get(int(entity['start_token']))
        if paragraph_index is None:
            continue
        for alias in proper_names.get(entity['COREF'], []):
            paragraph_keywords[paragraph_index].add(alias.lower())
        if entity['prop'] == 'PROP':
            cleaned = clean_entity_name(entity['text']).lower()
            if sum(char.isalpha() for char in cleaned) >= 2:
                paragraph_keywords[paragraph_index].add(cleaned)

    propn_run: list[dict] = []
    for token in [*tokens, None]:
        if (
            token is not None
            and token['POS_tag'] == 'PROPN'
            and (not propn_run or (
                token['sentence_ID'] == propn_run[-1]['sentence_ID']
                and token_paragraph[int(token['token_ID_within_document'])]
                == token_paragraph[int(propn_run[-1]['token_ID_within_document'])]
            ))
        ):
            propn_run.append(token)
            continue
        if propn_run:
            paragraph_index = token_paragraph[int(propn_run[0]['token_ID_within_document'])]
            span_text = text[int(propn_run[0]['byte_onset']):int(propn_run[-1]['byte_offset'])]
            cleaned = clean_entity_name(span_text).lower()
            if sum(char.isalpha() for char in cleaned) >= 2:
                paragraph_keywords[paragraph_index].add(cleaned)
            propn_run = []
            if token is not None and token['POS_tag'] == 'PROPN':
                propn_run.append(token)

    paragraph_quotes = [[] for _ in paragraph_spans]
    for quote in quotes:
        quote_start = int(quote['quote_start'])
        quote_end = int(quote['quote_end'])
        start = int(token_by_id[quote_start]['byte_onset'])
        end = int(token_by_id[quote_end]['byte_offset'])
        speaker_id = quote['char_id']
        if speaker_id in {'', 'None', 'null'}:
            speaker_id = None
        else:
            speaker_id = str(speaker_id)

        for index, paragraph in enumerate(paragraph_spans):
            clip_start = max(start, paragraph['start'])
            clip_end = min(end, paragraph['end'])
            if clip_start >= clip_end:
                continue
            paragraph_quotes[index].append(
                {
                    'text': text[clip_start:clip_end],
                    'speaker_id': speaker_id,
                    'speaker': names.get(speaker_id) if speaker_id is not None else None,
                    'start': clip_start,
                    'end': clip_end,
                }
            )

    labeled_paragraphs = []
    for paragraph, quotes_for_paragraph, keywords_for_paragraph in zip(
        paragraph_spans, paragraph_quotes, paragraph_keywords
    ):
        speakers = []
        seen_speakers = set()
        for quote in quotes_for_paragraph:
            speaker_id = quote['speaker_id']
            if speaker_id is not None and speaker_id not in seen_speakers:
                seen_speakers.add(speaker_id)
                speakers.append(
                    {
                        'character_id': speaker_id,
                        'name': names.get(speaker_id),
                    }
                )
        labeled_paragraphs.append(
            {
                **paragraph,
                'has_dialogue': bool(quotes_for_paragraph),
                'speakers': speakers,
                'quotes': quotes_for_paragraph,
                'keywords': sorted(keywords_for_paragraph),
            }
        )
    return labeled_paragraphs


def run_booknlp(booknlp, paragraphs: list[str]) -> dict:
    """Run ModernBookNLP and return raw tokens, quotes, entities, and resolved names."""
    text, paragraph_spans = combine_paragraphs(paragraphs)

    with tempfile.TemporaryDirectory(prefix='pedant-booknlp-') as directory:
        os.makedirs(os.path.join(os.getcwd(), 'examples'), exist_ok=True)
        input_path = os.path.join(directory, 'text.txt')

        with open(input_path, 'w', encoding='utf-8', newline='\n') as input_file:
            input_file.write(text)

        booknlp.process(input_path, directory, 'text')

        with open(os.path.join(directory, 'text.tokens'), encoding='utf-8', newline='') as file:
            tokens = list(csv.DictReader(file, delimiter='\t', quoting=csv.QUOTE_NONE))
        with open(os.path.join(directory, 'text.quotes'), encoding='utf-8', newline='') as file:
            quotes = list(csv.DictReader(file, delimiter='\t', quoting=csv.QUOTE_NONE))
        entities, proper_names = read_entities(directory, 'text')
        labeled_paragraphs = build_paragraph_labels(text, paragraph_spans, directory, 'text')

        return {
            'text': text,
            'paragraph_spans': paragraph_spans,
            'tokens': tokens,
            'quotes': quotes,
            'entities': entities,
            'proper_names': proper_names,
            'labeled_paragraphs': labeled_paragraphs,
        }


def label_paragraphs(booknlp, paragraphs: list[str]) -> list[dict]:
    """Run ModernBookNLP and map its quote and speaker output back to paragraphs.

    Args:
        booknlp: The initialized ModernBookNLP instance.
        paragraphs: A list of paragraphs.

    Returns:
        A list of dicts containing the quote spans and speaker IDs for each paragraph.
    """

    text, paragraph_spans = combine_paragraphs(paragraphs)

    with tempfile.TemporaryDirectory(prefix='pedant-booknlp-') as directory:
        os.makedirs(os.path.join(os.getcwd(), 'examples'), exist_ok=True)
        input_path = os.path.join(directory, 'text.txt')

        with open(input_path, 'w', encoding='utf-8', newline='\n') as input_file:
            input_file.write(text)

        booknlp.process(input_path, directory, 'text')

        labelled_paragraphs = build_paragraph_labels(text, paragraph_spans, directory, 'text')

        return labelled_paragraphs


def main():
    if not sys.flags.utf8_mode:
        os.execv(sys.executable, [sys.executable, '-X', 'utf8', *sys.argv])

    source_paragraphs = load_example_epub_paragraphs()
    source_name = str(example_epub_path)
    book_id = 'lightning-thief'
    combined_text, _ = combine_paragraphs(source_paragraphs)
    output_dir = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        'output',
    )
    booknlp, torch = load_booknlp(batch_size=4, threads=6)

    os.makedirs(output_dir, exist_ok=True)
    original_directory = os.getcwd()
    try:
        with tempfile.TemporaryDirectory(prefix='modernbooknlp-') as working_directory:
            os.makedirs(os.path.join(working_directory, 'examples'))
            os.chdir(working_directory)
            print(f'Running ModernBookNLP on {len(combined_text.split())} words. CUDA: {torch.cuda.is_available()}')
            labeled_paragraphs = label_paragraphs(booknlp, source_paragraphs)
    finally:
        os.chdir(original_directory)

    result_path = os.path.join(output_dir, f'{book_id}.paragraphs.json')
    with open(result_path, 'w', encoding='utf-8') as result_file:
        result_file.write(
            json.dumps(
                {
                    'source': source_name,
                    'book_id': book_id,
                    'paragraphs': labeled_paragraphs,
                },
                ensure_ascii=False,
                indent=2,
            )
            + '\n'
        )
    print(f'Wrote paragraph speaker labels to {result_path}')


if __name__ == '__main__':
    main()