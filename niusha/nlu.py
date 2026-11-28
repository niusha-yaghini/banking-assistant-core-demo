"""Pinned MiniLM inference and bounded asynchronous admission."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter
from typing import Protocol

from tools.niusha_mvp.prepare import BIO, LABELS, normalize, tokens

from .contracts import EntityCandidate, InferenceModel, NLUResult


class InferenceUnavailable(RuntimeError):
    """No inference slot or valid interpretation is available."""


class InferenceWorker(Protocol):
    async def infer(self, text: str) -> NLUResult: ...


class MiniLM:
    def __init__(self, checkpoint: Path, cpu_threads: int = 4):
        import torch
        from transformers import AutoModel, AutoTokenizer
        from tools.niusha_mvp.train import MODEL, REVISION, Classifier

        torch.set_num_threads(cpu_threads)
        self.torch = torch
        self.identifier = MODEL
        self.revision = REVISION
        self.tokenizer = AutoTokenizer.from_pretrained(
            checkpoint / "encoder", use_fast=True, local_files_only=True)
        if not self.tokenizer.is_fast:
            raise ValueError("MiniLM requires fast offset mappings")
        encoder = AutoModel.from_pretrained(checkpoint / "encoder", local_files_only=True)
        heads = torch.load(checkpoint / "heads.pt", map_location="cpu", weights_only=True)
        if tuple(heads["intent_labels"]) != LABELS or tuple(heads["bio_labels"]) != BIO:
            raise ValueError("Checkpoint vocabulary does not match runtime contracts")
        self.model = Classifier(encoder, len(LABELS), joint=True)
        self.model.intent.load_state_dict(heads["intent"])
        self.model.bio.load_state_dict(heads["bio"])
        self.model.eval()
        self.max_tokens = encoder.config.max_position_embeddings - self.tokenizer.pad_token_id - 1

    def infer(self, text: str) -> NLUResult:
        start = perf_counter()
        normalized, alignment = normalize(text)
        encoded = self.tokenizer(normalized, return_tensors="pt", return_offsets_mapping=True,
                                 return_special_tokens_mask=True, verbose=False)
        if not normalized or encoded["input_ids"].shape[-1] > self.max_tokens:
            raise InferenceUnavailable("Text exceeds the supported model input")
        with self.torch.inference_mode():
            intent, bio = self.model(encoded["input_ids"], encoded["attention_mask"])
        scores = dict(zip(LABELS, intent[0].sigmoid().tolist()))
        threshold = .5
        offsets = encoded["offset_mapping"][0].tolist()
        predicted_tags = bio[0].argmax(-1).tolist()
        entities = decode_spans(normalized, alignment, offsets, predicted_tags)
        return NLUResult(normalized_text=normalized, intent_scores=scores,
                         predicted_capabilities=tuple(label for label in LABELS if scores[label] >= threshold),
                         intent_logits=dict(zip(LABELS, intent[0].tolist())),
                         intent_thresholds=dict.fromkeys(LABELS, threshold),
                         entities=entities, model_identifier=self.identifier, model_revision=self.revision,
                         inference_ms=round((perf_counter() - start) * 1000, 3))


def decode_spans(text: str, alignment: list, offsets: list, labels: list) -> tuple[EntityCandidate, ...]:
    # Use canonical word boundaries and first overlapping model piece, as during training.
    words = tokens(text, [])
    pieces = iter(zip(offsets, labels))
    indices = {}
    cursor = 0
    for (left, right), label in pieces:
        while left < right and text[left].isspace():
            left += 1
        if left == right:
            continue
        while cursor < len(words) and words[cursor]["span"][1] <= left:
            cursor += 1
        if cursor == len(words):
            break
        a, b = words[cursor]["span"]
        if a <= left < right <= b:
            indices.setdefault(cursor, BIO[label])
    entities = []
    for i, word in enumerate(words):
        tag = indices.get(i, "O")
        if tag == "O":
            continue
        a, b = word["span"]
        kind = tag[2:]
        if tag.startswith("I-") and entities and i > 0 and indices.get(i - 1, "O")[2:] == kind:
            previous = entities[-1]
            entities[-1] = previous.model_copy(update={
                "normalized_span": (previous.normalized_span[0], b),
                "original_span": (previous.original_span[0], alignment[b - 1][1])})
        else:
            entities.append(EntityCandidate(entity_id=f"e{len(entities) + 1}", entity_type=kind,
                                            normalized_span=(a, b),
                                            original_span=(alignment[a][0], alignment[b - 1][1])))
    return tuple(entities)


class BoundedInference:
    def __init__(self, model: InferenceModel, workers: int = 1, capacity: int = 2, timeout: float = 10):
        if not 0 < workers <= capacity:
            raise ValueError("Invalid inference capacity")
        self.model = model
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="niusha-nlu")
        self.capacity = capacity
        self.inflight = 0
        self.timeout = timeout

    async def infer(self, text: str) -> NLUResult:
        if self.inflight >= self.capacity:
            raise InferenceUnavailable("Inference queue full")
        self.inflight += 1
        future = asyncio.get_running_loop().run_in_executor(self.pool, self.model.infer, text)
        future.add_done_callback(self._release)
        try:
            return await asyncio.wait_for(asyncio.shield(future), self.timeout)
        except asyncio.TimeoutError as error:
            raise InferenceUnavailable("Inference timed out") from error
        except InferenceUnavailable:
            raise
        except (RuntimeError, ValueError) as error:
            raise InferenceUnavailable("Inference failed") from error

    def _release(self, future: asyncio.Future) -> None:
        self.inflight -= 1
        if not future.cancelled():
            future.exception()

    async def close(self) -> None:
        await asyncio.to_thread(self.pool.shutdown, wait=True, cancel_futures=True)
