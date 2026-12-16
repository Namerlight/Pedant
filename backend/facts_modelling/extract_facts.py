from character_modelling.extract_characters import clean_entity_name

third_person_pronouns = {'he', 'him', 'his', 'she', 'her', 'hers', 'it', 'its', 'they', 'them', 'their'}
possessive_pronouns = {'his', 'her', 'its', 'their'}
abstract_have_nouns = {
    'chance', 'choice', 'doubt', 'feeling', 'idea', 'look',
    'need', 'plan', 'reason', 'right', 'sense', 'thought', 'time', 'way',
}


def find_quote_ranges(paragraph_text: str, paragraph_start: int) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    quote_start = None
    closing_chars: set[str] = set()
    for index, char in enumerate(paragraph_text):
        prev_char = paragraph_text[index - 1] if index > 0 else ' '
        next_char = paragraph_text[index + 1] if index + 1 < len(paragraph_text) else ' '
        if quote_start is None:
            if char in {'"', '“'}:
                quote_start = paragraph_start + index
                closing_chars = {'"', '”'}
            elif char in {"'", '‘'} and not prev_char.isalpha():
                quote_start = paragraph_start + index
                closing_chars = {"'", '’'}
        elif char in closing_chars:
            if char in {"'", '’'} and prev_char.isalpha() and next_char.isalpha():
                continue
            ranges.append((quote_start, paragraph_start + index + 1))
            quote_start = None
    return ranges


def collect_subtree_ids(root_id: int, children_by_id: dict[int, list[dict]], stop_deps: set[str] | None = None) -> list[int]:
    visited = [root_id]
    stack = [root_id]
    while stack:
        current = stack.pop()
        for child in children_by_id.get(current, []):
            if stop_deps and child['dep'] in stop_deps:
                continue
            visited.append(child['id'])
            stack.append(child['id'])
    return sorted(visited)


def collect_modifiers(noun_token: dict, children_by_id: dict[int, list[dict]], excluded_ids: set[int]) -> list[dict]:
    modifiers: list[dict] = []
    for child in children_by_id.get(noun_token['id'], []):
        if child['id'] in excluded_ids:
            continue
        if child['dep'] in {'amod', 'nummod'} or (
            child['dep'] == 'compound' and child['pos'] in {'NOUN', 'PROPN', 'ADJ'}
        ):
            for sub_id in collect_subtree_ids(child['id'], children_by_id):
                if sub_id not in excluded_ids:
                    modifiers.append(sub_id)
    return sorted(set(modifiers))


def replace_span(text: str, base_start: int, base_end: int, target_start: int, target_end: int, replacement: str) -> str:
    if target_start < base_start or target_end > base_end:
        return text[base_start:base_end]
    return text[base_start:target_start] + replacement + text[target_end:base_end]


def finalize_sentence(sentence: str, pattern: str | None = None) -> str:
    if pattern:
        print(f'Rewrite Pattern: {pattern}')
    print(f'Rewrite Input: {sentence}')
    cleaned = ' '.join(sentence.split()).strip(' ,;:')
    if not cleaned:
        return ''
    print(f'Normalized Claim: {cleaned}')
    cleaned = cleaned[0].upper() + cleaned[1:]
    print(f'Capitalized Claim: {cleaned}')
    if cleaned[-1] not in '.!?':
        cleaned += '.'
    print(f'Finalized Claim: {cleaned}')
    return cleaned


def extract_claims(parsed: dict) -> list[dict]:
    """Return entity description claims ({entity, aliases, text, start, end, claim}) in the last paragraph."""
    text = parsed['text']
    paragraph_spans = parsed['paragraph_spans']
    if not paragraph_spans:
        print('Active Paragraph: None')
        print('Extracted Claims: []')
        return []

    active_span = paragraph_spans[-1]
    para_start = active_span['start']
    para_end = active_span['end']
    para_text = active_span['text']

    quote_char_ranges = find_quote_ranges(para_text, para_start)
    print(f'Active Paragraph: {para_text}')
    print(f'Paragraph Span: {para_start}:{para_end}')
    print(f'Quoted Text: {[text[start - para_start:end - para_start] for start, end in quote_char_ranges]}')
    print(f'Parsed Entities: {[entity["text"] for entity in parsed["entities"]]}')

    token_by_id: dict[int, dict] = {}
    children_by_id: dict[int, list[dict]] = {}
    active_ids: set[int] = set()

    for raw in parsed['tokens']:
        token_id = int(raw['token_ID_within_document'])
        head_id = int(raw['syntactic_head_ID'])
        onset = int(raw['byte_onset'])
        offset = int(raw['byte_offset'])
        token = {
            'id': token_id,
            'sent': int(raw['sentence_ID']),
            'word': raw['word'],
            'lemma': raw['lemma'].lower(),
            'pos': raw['POS_tag'],
            'tag': raw['fine_POS_tag'],
            'dep': raw['dependency_relation'],
            'head': head_id,
            'onset': onset,
            'offset': offset,
        }
        token_by_id[token_id] = token
        if head_id != token_id:
            children_by_id.setdefault(head_id, []).append(token)
        in_char_quote = any(q_start < offset and onset < q_end for q_start, q_end in quote_char_ranges)
        if para_start <= onset and offset <= para_end and not in_char_quote:
            active_ids.add(token_id)

    active_token_details = [
        (token_by_id[token_id]['word'], token_by_id[token_id]['pos'], token_by_id[token_id]['dep'])
        for token_id in sorted(active_ids)
    ]
    print(f'Active Tokens: {active_token_details}')

    proper_names = parsed['proper_names']
    mentions: list[dict] = []
    covered_ids: set[int] = set()

    for entity in parsed['entities']:
        print(f'Entity Candidate: {entity["text"]} ({entity["prop"]})')
        start_tok = int(entity['start_token'])
        end_tok = int(entity['end_token'])
        span_ids = list(range(start_tok, end_tok + 1))
        if not all(tok_id in active_ids for tok_id in span_ids):
            print(f'Entity Candidate Skipped: {entity["text"]}')
            continue
        coref_aliases = proper_names.get(entity['COREF'], [])
        print(f'Coreference Aliases: {entity["text"]} -> {coref_aliases}')
        if entity['prop'] == 'PROP':
            mention_clean = clean_entity_name(entity['text'])
            canonical = coref_aliases[0] if coref_aliases else mention_clean
            if sum(char.isalpha() for char in canonical) < 2:
                print(f'Entity Candidate Skipped: {canonical}')
                continue
            aliases = list(dict.fromkeys([*(name.lower() for name in coref_aliases), mention_clean.lower()]))
            mentions.append({
                'start_tok': start_tok,
                'end_tok': end_tok,
                'prop': 'PROP',
                'entity': canonical,
                'aliases': [alias for alias in aliases if sum(c.isalpha() for c in alias) >= 2],
            })
            print(f'Resolved Entity: {entity["text"]} -> {canonical}')
            covered_ids.update(span_ids)
        elif entity['prop'] == 'PRON' and coref_aliases:
            word_lower = entity['text'].strip().lower()
            if word_lower not in third_person_pronouns:
                print(f'Pronoun Candidate Skipped: {entity["text"]}')
                continue
            mentions.append({
                'start_tok': start_tok,
                'end_tok': end_tok,
                'prop': 'PRON',
                'entity': coref_aliases[0],
                'aliases': [name.lower() for name in coref_aliases],
            })
            print(f'Resolved Pronoun: {entity["text"]} -> {coref_aliases[0]}')
            covered_ids.update(span_ids)
        elif entity['prop'] == 'PRON':
            print(f'Pronoun Candidate Skipped: {entity["text"]}')

    propn_run: list[int] = []
    for tok_id in [*sorted(active_ids), None]:
        tok = token_by_id[tok_id] if tok_id is not None else None
        if (
            tok is not None
            and tok['pos'] == 'PROPN'
            and tok_id not in covered_ids
            and (not propn_run or (tok_id == propn_run[-1] + 1 and tok['sent'] == token_by_id[propn_run[-1]]['sent']))
        ):
            propn_run.append(tok_id)
            continue
        if propn_run:
            raw_span = text[token_by_id[propn_run[0]]['onset']:token_by_id[propn_run[-1]]['offset']]
            cleaned = clean_entity_name(raw_span)
            print(f'Proper Noun Candidate: {raw_span} -> {cleaned}')
            if sum(char.isalpha() for char in cleaned) >= 2:
                mentions.append({
                    'start_tok': propn_run[0],
                    'end_tok': propn_run[-1],
                    'prop': 'PROP',
                    'entity': cleaned,
                    'aliases': [cleaned.lower()],
                })
                print(f'Proper Noun Entity: {cleaned}')
            propn_run = []
            if tok is not None and tok['pos'] == 'PROPN' and tok_id not in covered_ids:
                propn_run.append(tok_id)

    print(f'Entity Mentions: {[(mention["entity"], mention["aliases"]) for mention in mentions]}')

    claims: list[dict] = []
    seen_spans: set[tuple[int, int]] = set()

    for mention in sorted(mentions, key=lambda item: item['start_tok']):
        print(f'Analyzing Mention: {mention["entity"]} ({mention["prop"]})')
        start_tok = mention['start_tok']
        end_tok = mention['end_tok']
        span_set = set(range(start_tok, end_tok + 1))
        head_tok = token_by_id[end_tok]
        for tok_id in range(start_tok, end_tok + 1):
            candidate = token_by_id[tok_id]
            if candidate['head'] not in span_set or candidate['head'] == tok_id:
                head_tok = candidate
                break

        print(f'Mention Head: {head_tok["word"]} ({head_tok["dep"]})')
        entity_name = mention['entity']
        ent_onset = token_by_id[start_tok]['onset']
        ent_offset = token_by_id[end_tok]['offset']

        # Pattern 1: Copular ("be") or static "have" clause about the entity or its attribute noun.
        subject_tok = None
        if head_tok['dep'] in {'nsubj', 'nsubjpass'}:
            subject_tok = head_tok
        elif head_tok['dep'] == 'poss':
            parent = token_by_id.get(head_tok['head'])
            if parent and parent['dep'] in {'nsubj', 'nsubjpass'}:
                subject_tok = parent
        elif head_tok['dep'] == 'pobj':
            prep = token_by_id.get(head_tok['head'])
            if prep and prep['lemma'] == 'of':
                parent = token_by_id.get(prep['head'])
                if parent and parent['dep'] in {'nsubj', 'nsubjpass'}:
                    subject_tok = parent

        if subject_tok is not None:
            print(f'Entity Subject: {subject_tok["word"]}')
            verb = token_by_id.get(subject_tok['head'])
            if verb and verb['sent'] == head_tok['sent'] and verb['dep'] not in {'aux', 'auxpass'}:
                print(f'Entity Predicate: {verb["word"]} ({verb["lemma"]})')
                verb_children = children_by_id.get(verb['id'], [])
                is_be = verb['lemma'] == 'be' and any(
                    child['dep'] in {'acomp', 'attr', 'prep', 'oprd'} for child in verb_children
                )
                dobj = next((child for child in verb_children if child['dep'] == 'dobj'), None)
                is_have = (
                    verb['lemma'] == 'have'
                    and dobj is not None
                    and dobj['lemma'] not in abstract_have_nouns
                    and bool(collect_modifiers(dobj, children_by_id, span_set))
                )
                print(f'Copular Match: {is_be}; Static Have Match: {is_have}')
                if is_be or is_have:
                    print(f'Claim Pattern Match: {"copular" if is_be else "static-have"} clause')
                    clause_ids = set(collect_subtree_ids(subject_tok['id'], children_by_id))
                    clause_ids.add(verb['id'])
                    for child in verb_children:
                        if child['dep'] in {'neg', 'acomp', 'attr', 'prep', 'oprd', 'dobj', 'advmod'}:
                            clause_ids.update(collect_subtree_ids(child['id'], children_by_id, {'advcl', 'ccomp'}))
                    clause_ids = {tok_id for tok_id in clause_ids if tok_id in active_ids}
                    if clause_ids:
                        c_start = token_by_id[min(clause_ids)]['onset']
                        c_end = token_by_id[max(clause_ids)]['offset']
                        if (c_start, c_end) not in seen_spans:
                            seen_spans.add((c_start, c_end))
                            raw_clause = text[c_start:c_end]
                            print(f'Claim Source: {raw_clause}')
                            if mention['prop'] == 'PRON':
                                pron_word = text[ent_onset:ent_offset].strip().lower()
                                replacement = f"{entity_name}'s" if pron_word in possessive_pronouns else entity_name
                                print(f'Entity Substitution: {text[ent_onset:ent_offset]} -> {replacement}')
                                raw_clause = replace_span(text, c_start, c_end, ent_onset, ent_offset, replacement)
                                print(f'Claim Rewrite Source: {raw_clause}')
                            claims.append({
                                'entity': entity_name,
                                'aliases': mention['aliases'],
                                'text': text[c_start:c_end],
                                'start': c_start - para_start,
                                'end': c_end - para_start,
                                'claim': finalize_sentence(raw_clause, 'copular or static-have clause'),
                            })
                        continue

        # Pattern 2: Modified noun + "of" + Entity (e.g. "the white walls of Winterfell").
        if head_tok['dep'] == 'pobj':
            prep = token_by_id.get(head_tok['head'])
            noun = token_by_id.get(prep['head']) if prep else None
            if prep and prep['lemma'] == 'of' and noun and noun['pos'] in {'NOUN', 'PROPN'}:
                excluded = set(collect_subtree_ids(prep['id'], children_by_id)) | span_set
                mod_ids = collect_modifiers(noun, children_by_id, excluded)
                if mod_ids:
                    print('Claim Pattern Match: modified noun of entity')
                    phrase_ids = [tok_id for tok_id in [*mod_ids, noun['id'], *range(prep['id'], end_tok + 1)] if tok_id in active_ids]
                    p_start = token_by_id[min(phrase_ids)]['onset']
                    p_end = token_by_id[max(phrase_ids)]['offset']
                    print(f'Claim Source: {text[p_start:p_end]}')
                    if (p_start, p_end) not in seen_spans:
                        seen_spans.add((p_start, p_end))
                        mod_text = text[token_by_id[min(mod_ids)]['onset']:token_by_id[max(mod_ids)]['offset']]
                        copula = 'are' if noun['tag'] in {'NNS', 'NNPS'} else 'is'
                        claims.append({
                            'entity': entity_name,
                            'aliases': mention['aliases'],
                            'text': text[p_start:p_end],
                            'start': p_start - para_start,
                            'end': p_end - para_start,
                            'claim': finalize_sentence(
                                f"The {noun['word']} of {entity_name} {copula} {mod_text}",
                                'modified noun of entity',
                            ),
                        })
                    continue

        # Pattern 3: Possessive Entity + modified noun (e.g. "Winterfell's white walls", "its white walls").
        if head_tok['dep'] == 'poss':
            noun = token_by_id.get(head_tok['head'])
            if noun and noun['pos'] in {'NOUN', 'PROPN'}:
                poss_ids = set(collect_subtree_ids(head_tok['id'], children_by_id)) | span_set
                mod_ids = collect_modifiers(noun, children_by_id, poss_ids)
                if mod_ids:
                    print('Claim Pattern Match: possessive entity modifier')
                    phrase_ids = [tok_id for tok_id in [*poss_ids, *mod_ids, noun['id']] if tok_id in active_ids]
                    p_start = token_by_id[min(phrase_ids)]['onset']
                    p_end = token_by_id[max(phrase_ids)]['offset']
                    print(f'Claim Source: {text[p_start:p_end]}')
                    if (p_start, p_end) not in seen_spans:
                        seen_spans.add((p_start, p_end))
                        mod_text = text[token_by_id[min(mod_ids)]['onset']:token_by_id[max(mod_ids)]['offset']]
                        copula = 'are' if noun['tag'] in {'NNS', 'NNPS'} else 'is'
                        claims.append({
                            'entity': entity_name,
                            'aliases': mention['aliases'],
                            'text': text[p_start:p_end],
                            'start': p_start - para_start,
                            'end': p_end - para_start,
                            'claim': finalize_sentence(
                                f"The {noun['word']} of {entity_name} {copula} {mod_text}",
                                'possessive entity modifier',
                            ),
                        })
                    continue

        if mention['prop'] != 'PROP':
            continue

        # Pattern 4: Direct modifiers or appositives on a proper entity ("the bronze blade Riptide", "Winterfell, the southern capital").
        if head_tok['dep'] == 'appos':
            parent = token_by_id.get(head_tok['head'])
            if parent and parent['pos'] in {'NOUN', 'PROPN'}:
                mod_ids = collect_modifiers(parent, children_by_id, span_set | {head_tok['id']})
                if mod_ids:
                    print('Claim Pattern Match: direct appositive')
                    phrase_ids = [tok_id for tok_id in [*mod_ids, parent['id'], *span_set] if tok_id in active_ids]
                    p_start = token_by_id[min(phrase_ids)]['onset']
                    p_end = token_by_id[max(phrase_ids)]['offset']
                    print(f'Claim Source: {text[p_start:p_end]}')
                    if (p_start, p_end) not in seen_spans:
                        seen_spans.add((p_start, p_end))
                        desc_ids = sorted([*mod_ids, parent['id']])
                        desc = text[token_by_id[desc_ids[0]]['onset']:token_by_id[desc_ids[-1]]['offset']]
                        has_det = token_by_id[desc_ids[0]]['pos'] == 'DET'
                        article = '' if (has_det or parent['tag'] in {'NNS', 'NNPS'}) else ('an ' if desc[0].lower() in 'aeiou' else 'a ')
                        claims.append({
                            'entity': entity_name,
                            'aliases': mention['aliases'],
                            'text': text[p_start:p_end],
                            'start': p_start - para_start,
                            'end': p_end - para_start,
                            'claim': finalize_sentence(f'{entity_name} is {article}{desc}', 'direct appositive'),
                        })
                    continue

        appos_child = next((child for child in children_by_id.get(head_tok['id'], []) if child['dep'] == 'appos'), None)
        if appos_child is not None:
            appos_ids = [tok_id for tok_id in collect_subtree_ids(appos_child['id'], children_by_id) if tok_id in active_ids]
            if appos_ids:
                print('Claim Pattern Match: entity appositive')
                p_start = ent_onset
                p_end = token_by_id[max(appos_ids)]['offset']
                print(f'Claim Source: {text[p_start:p_end]}')
                if (p_start, p_end) not in seen_spans:
                    seen_spans.add((p_start, p_end))
                    desc = text[token_by_id[min(appos_ids)]['onset']:token_by_id[max(appos_ids)]['offset']]
                    claims.append({
                        'entity': entity_name,
                        'aliases': mention['aliases'],
                        'text': text[p_start:p_end],
                        'start': p_start - para_start,
                        'end': p_end - para_start,
                        'claim': finalize_sentence(f'{entity_name} is {desc}', 'entity appositive'),
                    })
                continue

        direct_mods = collect_modifiers(head_tok, children_by_id, span_set)
        if direct_mods:
            print('Claim Pattern Match: direct entity modifier')
            phrase_ids = [tok_id for tok_id in [*direct_mods, *span_set] if tok_id in active_ids]
            p_start = token_by_id[min(phrase_ids)]['onset']
            p_end = token_by_id[max(phrase_ids)]['offset']
            print(f'Claim Source: {text[p_start:p_end]}')
            if (p_start, p_end) not in seen_spans:
                seen_spans.add((p_start, p_end))
                first_mod = min(direct_mods)
                desc = text[token_by_id[first_mod]['onset']:token_by_id[max(direct_mods)]['offset']]
                has_noun = any(token_by_id[tok_id]['pos'] == 'NOUN' for tok_id in direct_mods)
                has_det = token_by_id[first_mod]['pos'] == 'DET'
                article = ('an ' if desc[0].lower() in 'aeiou' else 'a ') if (has_noun and not has_det) else ''
                claims.append({
                    'entity': entity_name,
                    'aliases': mention['aliases'],
                    'text': text[p_start:p_end],
                    'start': p_start - para_start,
                    'end': p_end - para_start,
                    'claim': finalize_sentence(f'{entity_name} is {article}{desc}', 'direct entity modifier'),
                })

    print(f'Extracted Claims: {[(claim["entity"], claim["claim"]) for claim in claims]}')
    return claims
