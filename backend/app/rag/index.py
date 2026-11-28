from dataclasses import dataclass
from threading import Lock

import faiss
import numpy as np
from langchain_text_splitters import RecursiveCharacterTextSplitter


@dataclass(frozen=True)
class Chunk:
    page: int
    text: str


def split_pages(pages: list[str], size: int, overlap: int) -> list[Chunk]:
    splitter = RecursiveCharacterTextSplitter(chunk_size=size, chunk_overlap=overlap)
    return [
        Chunk(page_number, chunk)
        for page_number, page in enumerate(pages, start=1)
        for chunk in splitter.split_text(page)
    ]


def split_structured_pages(pages, size: int, overlap: int) -> list[Chunk]:
    splitter = RecursiveCharacterTextSplitter(chunk_size=size, chunk_overlap=overlap)
    chunks = []
    heading = ""
    for number, blocks in enumerate(pages, start=1):
        prose = []

        def flush():
            chunks.extend(Chunk(number, prefix + text) for text in splitter.split_text("\n\n".join(prose)))
            prose.clear()

        prefix = f"Section: {heading}\n" if heading else ""
        for block in blocks:
            if block.kind == "heading":
                flush()
                heading = block.text
                prefix = f"Section: {heading}\n"
                prose.append(block.text)
            elif block.kind in {"row", "list"}:
                flush()
                # Preserve ordinary oversized rows intact. Bound pathological extracted cells.
                pieces = [block.text] if len(block.text) <= max(2400, size) else splitter.split_text(block.text)
                chunks.extend(Chunk(number, prefix + text) for text in pieces)
            else:
                prose.append(block.text)
        flush()
    return chunks


class SentenceEncoder:
    def __init__(self, model_name: str, revision: str | None = None):
        self.model_name = model_name
        self.revision = revision
        self.model = None
        self.lock = Lock()

    def encode(self, texts: list[str]) -> np.ndarray:
        with self.lock:
            if self.model is None:
                from sentence_transformers import SentenceTransformer

                self.model = SentenceTransformer(self.model_name, device="cpu", trust_remote_code=False,
                                                 revision=self.revision)
            return self.model.encode(texts, convert_to_numpy=True, show_progress_bar=False)


def normalized(vectors: np.ndarray) -> np.ndarray:
    result = np.array(vectors, dtype=np.float32, order="C", copy=True)
    faiss.normalize_L2(result)
    return result


class VectorIndex:
    def __init__(self, chunks: list[Chunk], vectors: np.ndarray):
        self.chunks = chunks
        vectors = normalized(vectors)
        self.index = faiss.IndexFlatIP(vectors.shape[1])
        self.index.add(vectors)

    def search(self, query: np.ndarray, limit: int) -> list[tuple[float, Chunk]]:
        scores, indices = self.index.search(query, min(limit, len(self.chunks)))
        return [(float(score), self.chunks[int(i)]) for score, i in zip(scores[0], indices[0]) if i >= 0]

    @classmethod
    def from_index(cls, chunks: list[Chunk], index):
        instance = cls.__new__(cls)
        instance.chunks = chunks
        instance.index = index
        return instance
