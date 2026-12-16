import argparse
import logging
import os
import random
import sys
import time

import torch
import torch.nn as nn
import torch.nn.functional as functional
from torch.utils.data import DataLoader
from transformers import AutoModel, AutoTokenizer

from character_modelling.data.dataset_processing import combine_and_normalize_datasets


model_name = 'answerdotai/ModernBERT-base'
validation_fraction = 0.1
default_output_directory = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    'output',
    'dialogue_embedder',
)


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


def split_records(
    records: list[dict[str, str]],
    seed: int,
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Randomly split each dataset while keeping at least one training record."""
    records_by_dataset = {}
    for record in records:
        records_by_dataset.setdefault(record['dataset'], []).append(record)

    random_generator = random.Random(seed)
    training_records = []
    validation_records = []
    for dataset in sorted(records_by_dataset):
        dataset_records = records_by_dataset[dataset]
        random_generator.shuffle(dataset_records)
        if len(dataset_records) < 2:
            training_records.extend(dataset_records)
            continue
        validation_count = min(
            len(dataset_records) - 1,
            max(1, round(len(dataset_records) * validation_fraction)),
        )
        validation_records.extend(dataset_records[:validation_count])
        training_records.extend(dataset_records[validation_count:])

    return training_records, validation_records


def evaluate(
    model: SpeakerClassifier,
    tokenizer: AutoTokenizer,
    examples: list[tuple[str, int]],
    device: torch.device,
    batch_size: int,
    max_length: int,
    loss_function: nn.Module,
) -> tuple[float, float]:
    batches = DataLoader(examples, batch_size=batch_size, shuffle=False)
    total_loss = 0.0
    correct = 0
    example_count = 0

    model.eval()
    with torch.inference_mode():
        for texts, labels in batches:
            encoded = tokenizer(
                list(texts),
                padding=True,
                truncation=True,
                max_length=max_length,
                return_tensors='pt',
            )
            input_ids = encoded['input_ids'].to(device)
            attention_mask = encoded['attention_mask'].to(device)
            labels = labels.to(device)
            logits = model(input_ids=input_ids, attention_mask=attention_mask)
            loss = loss_function(logits, labels)

            batch_count = labels.size(0)
            total_loss += loss.item() * batch_count
            correct += (logits.argmax(dim=1) == labels).sum().item()
            example_count += batch_count

    return total_loss / example_count, correct / example_count


def configure_logger(output_directory: str) -> logging.Logger:
    os.makedirs(output_directory, exist_ok=True)
    logger = logging.getLogger('dialogue_embedder_training')
    logger.setLevel(logging.INFO)
    logger.propagate = False
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()

    formatter = logging.Formatter(
        '%(asctime)s %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S',
    )
    file_handler = logging.FileHandler(
        os.path.join(output_directory, 'training.log'),
        mode='a',
        encoding='utf-8',
    )
    console_handler = logging.StreamHandler(sys.stdout)
    for handler in (file_handler, console_handler):
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    return logger


def save_encoder(
    model: SpeakerClassifier,
    tokenizer: AutoTokenizer,
    output_directory: str,
    max_length: int,
) -> None:
    os.makedirs(output_directory, exist_ok=True)
    model.encoder.config.dialogue_max_length = max_length
    model.encoder.save_pretrained(output_directory)
    tokenizer.save_pretrained(output_directory)


def main(arguments: argparse.Namespace) -> None:
    random.seed(arguments.seed)
    torch.manual_seed(arguments.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(arguments.seed)

    logger = configure_logger(arguments.output_directory)
    run_id = time.strftime('%Y%m%d-%H%M%S')
    checkpoint_directory = os.path.join(
        arguments.output_directory,
        'checkpoints',
        run_id,
    )
    logger.info(
        'Starting run: epochs=%d, batch_size=%d, learning_rate=%g, '
        'checkpoint_interval=%d, seed=%d',
        arguments.epochs,
        arguments.batch_size,
        arguments.learning_rate,
        arguments.checkpoint_interval,
        arguments.seed,
    )
    logger.info('Checkpoint snapshots will be saved under %s', checkpoint_directory)
    logger.info('Training log: %s', os.path.join(arguments.output_directory, 'training.log'))

    logger.info('Loading and normalizing dialogue datasets...')
    records = list(combine_and_normalize_datasets())
    if not records:
        raise ValueError('No dialogue records were loaded from the datasets.')

    training_records, validation_records = split_records(records, arguments.seed)
    speaker_keys = sorted(
        {
            (record['dataset'], record['work'], record['speaker'])
            for record in training_records
        }
    )
    if len(speaker_keys) < 2:
        raise ValueError('At least two distinct training speakers are required.')
    speaker_ids = {speaker: index for index, speaker in enumerate(speaker_keys)}
    examples = [
        (
            record['text'],
            speaker_ids[(record['dataset'], record['work'], record['speaker'])],
        )
        for record in training_records
    ]
    validation_examples = []
    unseen_validation_speakers = set()
    unseen_validation_lines = 0
    for record in validation_records:
        speaker = (record['dataset'], record['work'], record['speaker'])
        if speaker in speaker_ids:
            validation_examples.append((record['text'], speaker_ids[speaker]))
        else:
            unseen_validation_speakers.add(speaker)
            unseen_validation_lines += 1

    if not validation_examples:
        raise ValueError(
            'No validation lines belong to speakers represented in the training split.'
        )

    logger.info(
        f'Loaded {len(training_records):,} training lines across {len(speaker_ids):,} speakers; '
        f'{len(validation_records):,} validation lines across '
        f'{len(validation_examples):,} classifiable lines.'
    )
    split_counts = {}
    for split_name, records_for_split in (
        ('training', training_records),
        ('validation', validation_records),
    ):
        for record in records_for_split:
            counts = split_counts.setdefault(
                record['dataset'],
                {'training': 0, 'validation': 0},
            )
            counts[split_name] += 1
    logger.info(
        'Dataset split (training/validation): '
        + ', '.join(
            f'{dataset} {counts["training"]:,}/{counts["validation"]:,}'
            for dataset, counts in sorted(split_counts.items())
        )
    )
    if unseen_validation_speakers:
        logger.info(
            f'Excluded {unseen_validation_lines:,} validation lines from '
            f'{len(unseen_validation_speakers):,} speakers absent from training.'
        )
    logger.info('Loading tokenizer and model %s...', arguments.model_name)
    tokenizer = AutoTokenizer.from_pretrained(arguments.model_name)
    encoder = AutoModel.from_pretrained(arguments.model_name)
    model = SpeakerClassifier(encoder, len(speaker_ids))
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    model.to(device)

    batches = DataLoader(
        examples,
        batch_size=arguments.batch_size,
        shuffle=True,
    )
    optimizer = torch.optim.AdamW(model.parameters(), lr=arguments.learning_rate)
    loss_function = nn.CrossEntropyLoss()

    logger.info(
        f'Starting training on {device}: {len(examples):,} lines, '
        f'{len(batches):,} batches per epoch, batch size {arguments.batch_size}.'
    )

    log_interval = 1000
    best_validation_loss = float('inf')
    best_epoch = 0
    for epoch in range(arguments.epochs):
        model.train()
        total_loss = 0.0
        correct = 0
        example_count = 0
        interval_loss = 0.0
        interval_examples = 0
        interval_correct = 0
        interval_started = time.monotonic()
        epoch_started = interval_started

        for batch_index, (texts, labels) in enumerate(batches, start=1):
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
            batch_loss = loss.item()
            batch_correct = (logits.argmax(dim=1) == labels).sum().item()
            total_loss += batch_loss * batch_count
            correct += batch_correct
            example_count += batch_count
            interval_loss += batch_loss * batch_count
            interval_examples += batch_count
            interval_correct += batch_correct

            if batch_index % log_interval == 0 or batch_index == len(batches):
                interval_elapsed = time.monotonic() - interval_started
                progress = 100 * batch_index / len(batches)
                logger.info(
                    f'Epoch {epoch + 1}/{arguments.epochs} '
                    f'batch {batch_index:,}/{len(batches):,} ({progress:.1f}%) '
                    f'loss={interval_loss / interval_examples:.4f} '
                    f'accuracy={interval_correct / interval_examples:.4f} '
                    f'examples/s={interval_examples / interval_elapsed:.1f}'
                )
                interval_loss = 0.0
                interval_examples = 0
                interval_correct = 0
                interval_started = time.monotonic()

        logger.info(
            f'Epoch {epoch + 1}/{arguments.epochs}: '
            f'loss={total_loss / example_count:.4f}, '
            f'training_accuracy={correct / example_count:.4f}, '
            f'elapsed={time.monotonic() - epoch_started:.1f}s'
        )

        logger.info('Running validation on %s lines...', f'{len(validation_examples):,}')
        validation_started = time.monotonic()
        validation_loss, validation_accuracy = evaluate(
            model,
            tokenizer,
            validation_examples,
            device,
            arguments.batch_size,
            arguments.max_length,
            loss_function,
        )
        logger.info(
            f'Validation: loss={validation_loss:.4f}, '
            f'accuracy={validation_accuracy:.4f}, '
            f'elapsed={time.monotonic() - validation_started:.1f}s'
        )

        if (epoch + 1) % arguments.checkpoint_interval == 0:
            epoch_checkpoint = os.path.join(
                checkpoint_directory,
                f'epoch-{epoch + 1:02d}',
            )
            logger.info('Saving epoch checkpoint to %s...', epoch_checkpoint)
            save_encoder(model, tokenizer, epoch_checkpoint, arguments.max_length)

        if validation_loss < best_validation_loss:
            best_validation_loss = validation_loss
            best_epoch = epoch + 1
            logger.info('Saving best encoder to %s...', arguments.output_directory)
            save_encoder(model, tokenizer, arguments.output_directory, arguments.max_length)

    logger.info(
        f'Training complete. Best validation loss={best_validation_loss:.4f} '
        f'at epoch {best_epoch}; saved to {arguments.output_directory}.'
    )
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()


if __name__ == '__main__':

    parser = argparse.ArgumentParser(description='Train a dialogue-style embedder.')

    parser.add_argument('--model-name', default=model_name)
    parser.add_argument('--output-directory', default=default_output_directory)
    parser.add_argument('--epochs', type=int, default=30)
    parser.add_argument('--batch-size', type=int, default=64)
    parser.add_argument('--max-length', type=int, default=256)
    parser.add_argument('--learning-rate', type=float, default=2e-5)
    parser.add_argument('--checkpoint-interval', type=int, default=5)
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
    if arguments.checkpoint_interval < 1:
        parser.error('--checkpoint-interval must be at least 1.')

    main(arguments)
