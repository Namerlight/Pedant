import threading

from fastapi import BackgroundTasks, FastAPI
from pydantic import BaseModel

import ingest
from character_modelling import process_characters
from facts_modelling import process_facts

app = FastAPI(title="Pedant Backend")
context_paragraphs = 5

# Load ModernBookNLP and the NLI fact-check model in the background so /health answers straight away.
threading.Thread(target=process_characters.load, daemon=True).start()
threading.Thread(target=process_facts.load, daemon=True).start()


class WebpageRequest(BaseModel):
    url: str


class EpubRequest(BaseModel):
    path: str


class TextRequest(BaseModel):
    path: str


class PassageRequest(BaseModel):
    paragraphs: list[str]


@app.get("/health")
def health() -> dict[str, str | bool]:
    # model_ready / facts_ready: whether ModernBookNLP and the NLI model have finished loading.
    return {
        "status": "ok",
        "model_ready": process_characters.model_ready.is_set(),
        "facts_ready": process_facts.facts_ready.is_set(),
    }


@app.get("/sources")
def list_sources() -> list[dict[str, str]]:
    return ingest.store.list_sources()


@app.delete("/sources")
def delete_source(source_id: str) -> dict[str, str]:
    ingest.store.delete_source(source_id)
    return {"deleted": source_id}


# All source-add routes return the "processing" source at once; parsing, speaker labelling
# and embedding run after the response, and finish by marking the source "done".
@app.post("/sources/webpage")
def add_webpage(request: WebpageRequest, background_tasks: BackgroundTasks) -> dict[str, str]:
    background_tasks.add_task(ingest.process_webpage, request.url)
    return ingest.start_source(request.url, "webpage")


@app.post("/sources/epub")
def add_epub(request: EpubRequest, background_tasks: BackgroundTasks) -> dict[str, str]:
    background_tasks.add_task(ingest.process_epub, request.path)
    return ingest.start_source(request.path, "epub")


@app.post("/sources/text")
def add_text(request: TextRequest, background_tasks: BackgroundTasks) -> dict[str, str]:
    background_tasks.add_task(ingest.process_text, request.path)
    return ingest.start_source(request.path, "text")


# A query parameter rather than a path segment, because source IDs are URLs / file paths.
@app.get("/characters")
def list_characters(source_id: str) -> list[dict]:
    return ingest.list_characters(source_id)


# The last paragraph is the one being written; earlier ones give ModernBookNLP context for
# "he said". Returns null (skipped) while a book is using the model.
@app.post("/dialogue/attribute")
def attribute_dialogue(request: PassageRequest) -> list[dict] | None:
    return process_characters.attribute(request.paragraphs)


@app.post("/facts/check")
def check_facts(request: PassageRequest) -> list[dict] | None:
    return process_facts.check(request.paragraphs)


@app.post("/check/all")
def recheck_all(request: PassageRequest) -> list[dict] | None:
    results = []
    for index, paragraph in enumerate(request.paragraphs):
        if not paragraph.strip():
            results.append({"dialogue": [], "facts": []})
            continue

        start = max(0, index - context_paragraphs)
        context = [text for text in request.paragraphs[start : index + 1] if text.strip()]
        dialogue = process_characters.attribute(context)
        facts = process_facts.check(context)
        if dialogue is None or facts is None:
            return None
        results.append({"dialogue": dialogue, "facts": facts})
    return results
