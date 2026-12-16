import os
import threading

import torch
import torch.nn.functional as functional
from transformers import AutoModel, AutoTokenizer


model_directory = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    'output',
    'dialogue_embedder',
)
device = 'cpu'
tokenizer = None
encoder = None
max_length = 256
model_lock = threading.Lock()


def load() -> None:
    """Load the saved encoder and tokenizer once during backend startup."""
    global device, tokenizer, encoder, max_length
    if not os.path.isdir(model_directory):
        print(
            f'Dialogue style model not found at {model_directory}; '
            'dialogue style scores are unavailable.',
            flush=True,
        )
        return

    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    tokenizer = AutoTokenizer.from_pretrained(model_directory, local_files_only=True)
    encoder = AutoModel.from_pretrained(model_directory, local_files_only=True).to(device)
    encoder.eval()
    max_length = getattr(encoder.config, 'dialogue_max_length', max_length)
    print(f'Loaded dialogue style encoder from {model_directory} on {device}.', flush=True)


def is_ready() -> bool:
    return encoder is not None and tokenizer is not None


def mean_similarity(text: str, reference_lines: list[str]) -> float | None:
    """Return mean cosine similarity from one written line to its source lines."""
    if not is_ready() or not text.strip() or not reference_lines:
        return None

    with model_lock, torch.inference_mode():
        encoded = tokenizer(
            [text, *reference_lines],
            padding=True,
            truncation=True,
            max_length=max_length,
            return_tensors='pt',
        ).to(device)
        hidden = encoder(**encoded).last_hidden_state
        mask = encoded['attention_mask'].unsqueeze(-1).to(hidden.dtype)
        pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1)
        embeddings = functional.normalize(pooled, p=2, dim=1)
        return float((embeddings[1:] @ embeddings[0]).mean().item())
