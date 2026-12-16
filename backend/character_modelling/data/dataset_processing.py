import os
import re
import ast
import csv
import json
from collections.abc import Iterator


data_directory = os.path.dirname(os.path.abspath(__file__))


def normalize_text(text: str) -> str:
    text = re.sub(r"\s+(n['’]t|['’](?:s|re|ve|ll|d|m))\b", r"\1", text, flags=re.I)
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    text = re.sub(
        r"(?<!\w)(?:[A-Z][A-Z0-9'’.-]*\s+){2,}[A-Z][A-Z0-9'’.-]*(?=[.!?](?:\s|$))",
        " ",
        text,
    )
    return ' '.join(text.split())


def combine_and_normalize_datasets(
    root: str | os.PathLike = data_directory,
) -> Iterator[dict[str, str]]:
    """Yield records with dataset, split, work, speaker, and text fields."""
    root = os.fspath(root)

    for subset in ('scene', 'play'):
        for split in ('train', 'validation', 'test'):
            path = os.path.join(root, 'dramacv', subset, f'{split}.json')
            with open(path, encoding='utf-8') as file:
                examples = json.load(file)
            for index, example in enumerate(examples):
                work = f'dramacv:{subset}:{example["play_index"]}'
                speaker = f'{split}:{example["act_index"]}:{index}'
                for text in example['query'] + example['true_target']:
                    if text := normalize_text(text):
                        yield {'dataset': 'dramacv', 'split': split, 'work': work,
                               'speaker': speaker, 'text': text}

    pdnc_root = os.path.join(root, 'pdnc', 'data')
    for work_name in sorted(os.listdir(pdnc_root)):
        work_path = os.path.join(pdnc_root, work_name)
        quotes_path = os.path.join(work_path, 'quotation_info.csv')
        characters_path = os.path.join(work_path, 'character_info.csv')
        if not os.path.isfile(quotes_path):
            continue
        with open(characters_path, encoding='utf-8-sig', newline='') as file:
            aliases = {
                name.strip().casefold(): character['Character ID'].strip()
                for character in csv.DictReader(file)
                for name in [character['Main Name'], *ast.literal_eval(character['Aliases'])]
                if name and name.strip()
            }
        with open(quotes_path, encoding='utf-8-sig', newline='') as file:
            for quote in csv.DictReader(file):
                name = quote['speaker'].strip()
                if text := normalize_text(quote['quoteText']):
                    if name:
                        yield {'dataset': 'pdnc', 'split': 'all',
                               'work': f'pdnc:{work_name}',
                               'speaker': aliases.get(name.casefold(), name), 'text': text}

    seen_works = set()
    anita_root = os.path.join(root, 'anita')
    for work_name in sorted(os.listdir(anita_root)):
        work_path = os.path.join(anita_root, work_name)
        if not os.path.isdir(work_path):
            continue
        work = work_name.replace('_', '-').casefold()
        if work in seen_works:
            continue
        seen_works.add(work)
        for chapter_name in sorted(os.listdir(work_path)):
            if not chapter_name.endswith('.csv'):
                continue
            chapter_path = os.path.join(work_path, chapter_name)
            with open(chapter_path, encoding='utf-8-sig', newline='') as file:
                for row in csv.DictReader(file):
                    speaker = row['Speaker'].strip()
                    if speaker and speaker.casefold() != 'narrator':
                        if text := normalize_text(row['Text']):
                            yield {'dataset': 'anita', 'split': 'all',
                                   'work': f'anita:{work}', 'speaker': speaker, 'text': text}
