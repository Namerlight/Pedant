import argparse
import os
import random

import torch
import torch.nn as nn
import torch.nn.functional as functional
from torch.utils.data import DataLoader, Dataset
from transformers import AutoModel, AutoTokenizer

from character_modelling.data.dataset_processing import combine_and_normalize_datasets


model_name = 'answerdotai/ModernBERT-base'
default_output_directory = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    'output',
    'dialogue_embedder',
)


class DialogueDataset(Dataset):
    def __init__(self, examples: list[tuple[str, int]]):
        self.examples = examples

    def __len__(self) -> int:
        return len(self.examples)

    def __getitem__(self, index: int) -> tuple[str, int]:
        return self.examples[index]


class SpeakerClassifier(nn.Module):
    def __init__(self, encoder: nn.Module, speaker_count: int):
        super().__init__()
        self.encoder = encoder
        self.dropout = nn.Dropout(0.1)
        self.classifier = nn.Linear(encoder.config.hidden_size, speaker_count)

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor) -> torch.Tensor:
        hidden = self.encoder(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state
        mask = attention_mask.unsqueeze(-1).to(hidden.dtype)
        pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1)
        embeddings = functional.normalize(pooled, p=2, dim=1)
        return self.classifier(self.dropout(embeddings))


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description='Train a dialogue-style embedder.')
    parser.add_argument('--model-name', default=model_name)
    parser.add_argument('--output-directory', default=default_output_directory)
    parser.add_argument('--epochs', type=int, default=3)
    parser.add_argument('--batch-size', type=int, default=8)
    parser.add_argument('--max-length', type=int, default=256)
    parser.add_argument('--learning-rate', type=float, default=2e-5)
    parser.add_argument('--seed', type=int, default=42)
    arguments = parser.parse_args()
    if arguments.epochs < 1:
        parser.error('--epochs must be at least 1.')
    if arguments.batch_size < 1:
        parser.error('--batch-size must be at least 1.')
    if arguments.max_length < 1:
        parser.error('--max-length must be at least 1.')
    if arguments.learning_rate <= 0:
        parser.error('--learning-rate must be greater than 0.')
    return arguments


def main() -> None:
    arguments = parse_arguments()
    random.seed(arguments.seed)
    torch.manual_seed(arguments.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(arguments.seed)

    records = list(combine_and_normalize_datasets())
    if not records:
        raise ValueError('No dialogue records were loaded from the datasets.')

    speaker_keys = sorted(
        {
            (record['dataset'], record['work'], record['speaker'])
            for record in records
        }
    )
    if len(speaker_keys) < 2:
        raise ValueError('At least two distinct speakers are required for training.')
    speaker_ids = {speaker: index for index, speaker in enumerate(speaker_keys)}
    examples = [
        (
            record['text'],
            speaker_ids[(record['dataset'], record['work'], record['speaker'])],
        )
        for record in records
    ]

    tokenizer = AutoTokenizer.from_pretrained(arguments.model_name)
    encoder = AutoModel.from_pretrained(arguments.model_name)
    model = SpeakerClassifier(encoder, len(speaker_ids))
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    model.to(device)

    batches = DataLoader(
        DialogueDataset(examples),
        batch_size=arguments.batch_size,
        shuffle=True,
    )
    optimizer = torch.optim.AdamW(model.parameters(), lr=arguments.learning_rate)
    loss_function = nn.CrossEntropyLoss()

    print(
        f'Training on {len(examples)} dialogue lines from '
        f'{len(speaker_ids)} dataset/work/speaker classes using {device}.'
    )
    for epoch in range(arguments.epochs):
        model.train()
        total_loss = 0.0
        correct = 0
        example_count = 0

        for texts, labels in batches:
            encoded = tokenizer(
                list(texts),
                padding=True,
                truncation=True,
                max_length=arguments.max_length,
                return_tensors='pt',
            )
            input_ids = encoded['input_ids'].to(device)
            attention_mask = encoded['attention_mask'].to(device)
            labels = labels.to(device)

            optimizer.zero_grad(set_to_none=True)
            logits = model(input_ids=input_ids, attention_mask=attention_mask)
            loss = loss_function(logits, labels)
            loss.backward()
            optimizer.step()

            batch_count = labels.size(0)
            total_loss += loss.item() * batch_count
            correct += (logits.argmax(dim=1) == labels).sum().item()
            example_count += batch_count

        print(
            f'Epoch {epoch + 1}/{arguments.epochs}: '
            f'loss={total_loss / example_count:.4f}, '
            f'training_accuracy={correct / example_count:.4f}'
        )

    os.makedirs(arguments.output_directory, exist_ok=True)
    model.encoder.save_pretrained(arguments.output_directory)
    tokenizer.save_pretrained(arguments.output_directory)
    print(f'Saved dialogue embedder to {arguments.output_directory}')


if __name__ == '__main__':
    main()
