# Pedant

Uses an electron frontend and a python backend.

## Requirements

Use [uv](https://docs.astral.sh/uv/) for python setup.
* Node.js 22.12 or newer
* Python 3.12 or newer

## Setup

The frontend and backend need to be installed separately.

```bash
cd frontend && npm install
```

```bash
cd backend && uv sync
```

The dialogue similarity embedding model should be placed in `backend/character_modelling/output/dialogue_embedder` (checkpoints folder plus configs, safetensors and tokenizer files inside this)

To train the model, first run `download_datasets.sh` under `data` in `character_modelling`, then run train_embedder.py. The model will be saved to the output folder.

## Run

Start from the frontend directory. Electron starts the backend automatically.

```bash
cd frontend
npm run dev
```

## Description

When writing fiction, authenticity and accuracy
remain important. However, authors often don’t
have personal experience of what they’re writing
about. A classic example is of a novel set in a famous 
city like New York and London — whose author has never 
actually lived in either. Thus, they either have to do a copious 
amount of research, which detracts from writing time, or make
up the details of their own. If they pick the latter
route, many readers will have their immersion or
suspense-of-disbelief broken when they suddenly
see incongruous details.

Pedant is a writing app that notes all characters, objects and
factual information relevant to the parts being writ-
ten, and provides feedback in real time. It will not
generate text for the user, but rather highlight any
contradictions or incorrect information, or inconsistencies in character dialogue.

## System Design.

### Ingestion

The two scripts, parse_epub.py and
parse_webpage.py are used to parse any in-
put URLs or .epub files. Both of these use
BeautifulSoup4 to parse the HTML and XML
code.
The parsed text is chunked at the paragraph level.
If there are no paragraphs that can be extracted,
then we chunk every 5 sentences instead. After
chunking we use BAAI/bge-small-en-v1.5 as an
embedding model (discussed further in Section 1.1.
Once it is embedded, it is stored in a LanceDB
database. This is stored locally, not remotely. The
database has three tables, and the schema is shown
in Figure 1. At the moment, we actually only use
the Quotes table for the most part, since we do not
need to retrieve non-dialogue passages and text yet
in the current iteration.
The embedded chunks are also stored with a
lot of metadata. For the text chunks, we store the
paragraph indexes, any keywords in the text, and a
list of the speakers associated with any dialogue in
that chunk. The keywords part is actually blank at
this time, as we’re not doing keyword extraction yet.
The speakers are extracted by ModernBookNLP
(Michel et al., 2026).
ModernBookNLP can extract all the lines of dia-
logue and label each one with a character. For an
80,000 word book, it can do so in approximately
4-5 minutes on GPU. This is not horrible, but it
would be nicer if it was faster.

### Dialogue Consistency

![img.png](img.png)

We use three datasets: ANITA, DramaCV and PNDC. We train a _speaker classification_ model, then extract the final
layer embeddings to use as a dialogue embedding model. This model is then used to compare the similarity of a newly written line
of dialogue of a character to 8 prior lines of dialogue from that character (the 8 lines are selected using semantic similarity).

### Factual Consistency

We extract entities like nouns, proper nouns, pronouns, verbs, adjectives, etc. from the text, and generate claim sentences
from the written text. This is compared against 30 retrieved (on semantic similarity) sentences using ModernBERT-base-nli to see
if any show a high contradiction.

