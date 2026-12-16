import os
import re
import threading
import unicodedata

os.environ.setdefault('USE_TF', '0')

import numpy as np
import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

import ingest
from character_modelling import process_characters
from facts_modelling.extract_facts import extract_claims

nli_model_name = os.environ.get('PEDANT_NLI_MODEL', 'tasksource/ModernBERT-base-nli')
candidate_limit = 50
fallback_min_chunks = 8
max_evidence_windows = 30
nli_max_length = 512
entailment_threshold = 0.70
contradiction_threshold = 0.75
contradiction_margin = 0.25

facts_ready = threading.Event()
nli_lock = threading.Lock()
nli_tokenizer = None
nli_model = None
nli_device = 'cpu'
label_indices: dict[str, int] = {}


def encode_texts(texts: list[str]) -> list[list[float]]:
    """Encode strings into L2-normalized 384-d vectors."""
    if not texts:
        return []
    return ingest.embedding_model.encode(texts, normalize_embeddings=True).tolist()


def load() -> None:
    """Load the 3-class NLI model once during backend startup."""
    global nli_tokenizer, nli_model, nli_device, label_indices
    nli_device = 'cuda' if torch.cuda.is_available() else 'cpu'
    dtype = (
        torch.bfloat16
        if nli_device == 'cuda' and torch.cuda.is_bf16_supported()
        else torch.float32
    )
    nli_tokenizer = AutoTokenizer.from_pretrained(nli_model_name)
    nli_model = AutoModelForSequenceClassification.from_pretrained(
        nli_model_name,
        dtype=dtype,
        reference_compile=False,
    ).to(nli_device)
    nli_model.eval()
    label_indices = {
        label.lower(): int(index)
        for index, label in nli_model.config.id2label.items()
    }
    facts_ready.set()


def fold_accents(value: str) -> str:
    return unicodedata.normalize('NFKD', value).encode('ascii', 'ignore').decode('ascii').lower()


def retrieve_entity_chunks(claim_item: dict) -> list[dict]:
    """Fetch canon paragraphs for an entity via LanceStore keywords and accent-folded text fallback."""
    store = ingest.store
    if not store.database.table_exists([store.table_name]):
        return []

    claim_text = claim_item['claim']
    entity = claim_item['entity']
    vector = encode_texts([claim_text])[0]

    by_id: dict[str, dict] = {}
    for alias in claim_item['aliases']:
        for row in store.search_hybrid(text=claim_text, vector=vector, keyword=alias, limit=candidate_limit):
            by_id.setdefault(row['id'], row)

    if len(by_id) < fallback_min_chunks:
        print('Fallback search is running')
        folded_entity = fold_accents(entity)
        pattern = re.compile(rf"\b{re.escape(folded_entity)}\b")
        fallback_rows = [
            *store.search_text(entity, limit=candidate_limit),
            *store.search_hybrid(text=f'{entity} {claim_text}', vector=vector, limit=candidate_limit),
        ]
        for row in fallback_rows:
            title = fold_accents(str(row.get('metadata', {}).get('title', '')))
            if pattern.search(fold_accents(row['text'])) or pattern.search(title):
                by_id.setdefault(row['id'], row)

    return list(by_id.values())


def select_evidence_windows(
    claim_item: dict,
    chunks: list[dict],
) -> list[tuple[dict, str]]:
    """Rank overlapping three-sentence windows from source paragraphs."""
    windows: list[tuple[dict, str]] = []
    for chunk in chunks:
        sentences = [
            part.strip()
            for part in re.split(r'(?<=[.!?’”"])\s+', chunk['text'])
            if part.strip()
        ]
        if not sentences:
            continue
        if len(sentences) <= 3:
            windows.append((chunk, chunk['text']))
        else:
            for start in range(len(sentences) - 2):
                windows.append((chunk, ' '.join(sentences[start : start + 3])))

    if len(windows) <= max_evidence_windows:
        ranked_windows = windows
    else:
        claim_vector = np.asarray(encode_texts([claim_item['claim']])[0])
        window_vectors = np.asarray(encode_texts([text for _, text in windows]))
        scores = window_vectors @ claim_vector
        top_indices = np.argsort(-scores)[:max_evidence_windows]
        ranked_windows = [windows[int(index)] for index in top_indices]

    return ranked_windows


def evidence_versions(paragraph: str, premise_token_limit: int) -> list[str]:
    tokens = nli_tokenizer.encode(paragraph, add_special_tokens=False)
    if len(tokens) <= premise_token_limit:
        return [paragraph]
    return [
        nli_tokenizer.decode(tokens[:premise_token_limit], skip_special_tokens=True),
        nli_tokenizer.decode(tokens[-premise_token_limit:], skip_special_tokens=True),
    ]


def score_contradiction(claim_item: dict, chunks: list[dict]) -> dict | None:
    ranked_windows = select_evidence_windows(claim_item, chunks)
    if not ranked_windows:
        return None
    hypothesis = claim_item['claim']
    hypothesis_tokens = nli_tokenizer.encode(hypothesis, add_special_tokens=False)
    premise_token_limit = (
        nli_max_length
        - len(hypothesis_tokens)
        - nli_tokenizer.num_special_tokens_to_add(pair=True)
    )
    if premise_token_limit <= 0:
        raise ValueError('Claim exceeds the NLI model context window')

    evidence = [
        (chunk, version)
        for chunk, window in ranked_windows
        for version in evidence_versions(window, premise_token_limit)
    ]
    premises = [premise for _, premise in evidence]
    hypotheses = [hypothesis] * len(premises)

    for premise, hypothesis in zip(premises, hypotheses):
        print(f'NLI Input: Premise: {premise} | Hypothesis: {hypothesis}')

    with nli_lock, torch.no_grad():
        encoded = nli_tokenizer(
            premises,
            hypotheses,
            padding=True,
            truncation=True,
            max_length=nli_max_length,
            return_tensors='pt',
        ).to(nli_device)
        probabilities = torch.softmax(nli_model(**encoded).logits.float(), dim=-1).cpu()

    ent_idx = label_indices['entailment']
    con_idx = label_indices['contradiction']
    ordered_labels = sorted(label_indices.items(), key=lambda item: item[1])
    for row_probs in probabilities:
        scores = {
            label: round(row_probs[label_index].item(), 4)
            for label, label_index in ordered_labels
        }
        print(f'NLI Scores: {scores}')

    for row_probs in probabilities:
        if row_probs[ent_idx].item() >= entailment_threshold and row_probs[ent_idx] > row_probs[con_idx]:
            return None

    best_index = int(torch.argmax(probabilities[:, con_idx]).item())
    best_con = probabilities[best_index, con_idx].item()
    best_ent = probabilities[best_index, ent_idx].item()
    if best_con < contradiction_threshold or (best_con - best_ent) < contradiction_margin:
        return None

    best_chunk = evidence[best_index][0]
    source_title = best_chunk.get('metadata', {}).get('title') or best_chunk['source_ref']
    return {
        'text': claim_item['text'],
        'start': claim_item['start'],
        'end': claim_item['end'],
        'entity': claim_item['entity'],
        'claim': claim_item['claim'],
        'evidence': premises[best_index],
        'source_title': source_title,
        'location': best_chunk['location'],
        'score': round(best_con, 3),
    }


def check(paragraphs: list[str]) -> list[dict] | None:
    """Check entity descriptions in the last paragraph against canonical sources."""
    if not paragraphs or not paragraphs[-1].strip():
        return []
    if process_characters.books_in_progress or not facts_ready.is_set():
        return None

    parsed = process_characters.analyze_passage(paragraphs)
    if parsed is None:
        return None

    print(f'Passage Analysis: {len(parsed["tokens"])} tokens, {len(parsed["entities"])} entities')
    claims = extract_claims(parsed)
    if not claims:
        return []

    print(f'Extracted Entities: {[claim_item["entity"] for claim_item in claims]}')
    for claim_item in claims:
        print(f'Live Claim: {claim_item["text"]}')
        print(f'Rewritten Claim: {claim_item["claim"]}')

    inconsistencies: list[dict] = []
    for claim_item in claims:
        chunks = retrieve_entity_chunks(claim_item)
        if not chunks:
            continue
        flagged = score_contradiction(claim_item, chunks)
        if flagged is not None:
            inconsistencies.append(flagged)
    return inconsistencies
