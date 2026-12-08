"""The model ports for embedding and reranking (ticket 10).

`bge-m3` embeds chunk text and the query; `bge-reranker-v2-m3` scores (query, chunk) pairs. The
heavy imports happen only when a real model is made, so tests use a fake port and need no torch.
"""

from __future__ import annotations

import contextlib
import os
from collections.abc import Sequence
from typing import Protocol, runtime_checkable

GPU_FREE_GB = 3.0
CPU_THREADS = 16
MAX_TOKENS = 512
EMBED_BATCH = 8


class ModelOutOfMemory(RuntimeError):
    """The device ran out of memory. The caller halves the batch, then moves to the CPU."""


@runtime_checkable
class Embedder(Protocol):
    def encode(self, texts: Sequence[str]) -> list[list[float]]: ...


def choose_device(explicit: str | None = None) -> str:
    """`explicit` when given; otherwise GPU when at least 3 GB is free, else CPU."""
    if explicit:
        return explicit
    try:
        import torch

        if torch.cuda.is_available():
            free, _total = torch.cuda.mem_get_info()
            if free >= GPU_FREE_GB * 1024**3:
                return "cuda"
    except Exception:  # no torch, no CUDA, or a driver that cannot report memory
        pass
    return "cpu"


def configure_cpu() -> None:
    """Low priority on 16 threads, as the spec requires for the CPU path."""
    with contextlib.suppress(AttributeError, OSError):
        os.nice(10)
    try:
        import torch

        torch.set_num_threads(CPU_THREADS)
    except Exception:
        pass


class BgeM3:
    """`BAAI/bge-m3` as `halfvec(1024)` source vectors, batches of 8 at 512 tokens."""

    name = "bge-m3"

    def __init__(self, device: str = "cpu", *, batch_size: int = EMBED_BATCH) -> None:
        if device == "cpu":
            configure_cpu()
        from sentence_transformers import SentenceTransformer

        self.device = device
        self.batch_size = batch_size
        self.model = SentenceTransformer("BAAI/bge-m3", device=device)
        self.model.max_seq_length = MAX_TOKENS

    def encode(self, texts: Sequence[str]) -> list[list[float]]:
        try:
            vectors = self.model.encode(
                list(texts),
                batch_size=self.batch_size,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
        except RuntimeError as error:
            if "out of memory" in str(error).lower():
                raise ModelOutOfMemory(str(error)) from error
            raise
        return [list(vector) for vector in vectors]


class BgeReranker:
    """`BAAI/bge-reranker-v2-m3`, at most 512 tokens for each (query, chunk) pair."""

    def __init__(self, device: str | None = None) -> None:
        device = device or choose_device()
        if device == "cpu":
            configure_cpu()
        from sentence_transformers import CrossEncoder

        self.device = device
        self.model = CrossEncoder("BAAI/bge-reranker-v2-m3", device=device, max_length=MAX_TOKENS)

    def score(self, query: str, texts: Sequence[str]) -> list[float]:
        return [float(score) for score in self.model.predict([(query, text) for text in texts])]
