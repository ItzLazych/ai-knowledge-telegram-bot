from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader

SUPPORTED_EXTENSIONS: frozenset[str] = frozenset({".md", ".txt", ".pdf"})
_TOKEN_RE = re.compile(r"[a-zA-Zа-яА-ЯёЁ0-9]+")

# Простые стоп-слова RU/EN для повышения точности BM25
_STOPWORDS: frozenset[str] = frozenset(
    {
        "и", "в", "во", "на", "по", "к", "с", "со", "из", "у", "о", "об", "от", "до",
        "за", "для", "при", "или", "а", "но", "не", "ни", "как", "что", "это", "ли",
        "же", "бы", "вы", "мы", "он", "она", "они", "ваш", "ваша", "ваши", "наш",
        "the", "and", "for", "with", "from", "that", "this", "are", "you", "your",
    }
)


@dataclass(frozen=True, slots=True)
class DocumentChunk:
    doc_name: str
    chunk_index: int
    text: str
    tokens: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SearchHit:
    chunk: DocumentChunk
    score: float


def normalize_token(word: str) -> str:
    """Lightweight Russian/English token normalizer for BM25 matching without heavy stemmers."""
    w = word.lower().replace("ё", "е")
    if len(w) <= 3:
        return w
    # Усекаем базовые русские окончания для лучшего совпадения падежей
    if any("а" <= ch <= "я" for ch in w) and len(w) >= 5:
        for suffix in (
            "иями", "ями", "ами", "ого", "его", "ому", "ему", "ыми", "ими",
            "ение", "ания", "ений", "аний", "ость", "ией", "иях", "ов", "ев",
            "ей", "ой", "ий", "ый", "ая", "яя", "ое", "ее", "ые", "ие",
            "ом", "ем", "ам", "ям", "ах", "ях", "ую", "юю", "а", "я", "ы", "и", "у", "ю", "е", "о",
        ):
            if w.endswith(suffix) and len(w) - len(suffix) >= 3:
                w = w[: -len(suffix)]
                break
    return w


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for raw in _TOKEN_RE.findall(text):
        low = raw.lower().replace("ё", "е")
        if len(low) < 2 or low in _STOPWORDS:
            continue
        tokens.append(normalize_token(low))
    return tokens


def chunk_text(text: str, *, max_chars: int = 750, overlap_chars: int = 120) -> list[str]:
    cleaned = re.sub(r"\r\n?", "\n", text).strip()
    if not cleaned:
        return []

    paragraphs = [p.strip() for p in re.split(r"\n{2,}", cleaned) if p.strip()]
    chunks: list[str] = []
    current = ""

    for para in paragraphs:
        candidate = f"{current}\n\n{para}" if current else para
        if len(candidate) <= max_chars:
            current = candidate
            continue

        if current:
            chunks.append(current)
            tail = current[-overlap_chars:].strip() if overlap_chars > 0 else ""
            current = f"{tail}\n\n{para}" if tail and len(tail) + len(para) + 2 <= max_chars else para
        else:
            current = para

        while len(current) > max_chars:
            cut = current.rfind(" ", 0, max_chars)
            if cut < max_chars // 2:
                cut = max_chars
            chunks.append(current[:cut].strip())
            start = max(cut - overlap_chars, 0)
            current = current[start:].strip()

    if current:
        chunks.append(current)
    return chunks


def extract_text_from_file(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in {".md", ".txt"}:
        return path.read_text(encoding="utf-8", errors="replace")
    if suffix == ".pdf":
        reader = PdfReader(str(path))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n\n".join(p.strip() for p in pages if p.strip())
    raise ValueError(f"Неподдерживаемый формат файла: {suffix}")


class KnowledgeBase:
    """In-memory BM25 knowledge base indexed from .md, .txt, and .pdf files."""

    def __init__(self, knowledge_dir: Path | str, *, max_chars: int = 750) -> None:
        self._dir = Path(knowledge_dir)
        self._max_chars = max_chars
        self._chunks: list[DocumentChunk] = []
        self._doc_names: list[str] = []
        self._df: Counter[str] = Counter()
        self._avg_dl: float = 1.0

    @property
    def knowledge_dir(self) -> Path:
        return self._dir

    @property
    def document_names(self) -> tuple[str, ...]:
        return tuple(self._doc_names)

    @property
    def chunks_count(self) -> int:
        return len(self._chunks)

    def reload(self) -> tuple[int, int]:
        """Re-reads all supported documents and rebuilds the BM25 index."""
        self._dir.mkdir(parents=True, exist_ok=True)
        chunks: list[DocumentChunk] = []
        doc_names: list[str] = []

        files = sorted(
            p for p in self._dir.iterdir()
            if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
        )

        for file_path in files:
            raw_text = extract_text_from_file(file_path)
            pieces = chunk_text(raw_text, max_chars=self._max_chars)
            if not pieces:
                continue
            doc_names.append(file_path.name)
            for idx, piece in enumerate(pieces):
                toks = tuple(tokenize(piece))
                if toks:
                    chunks.append(DocumentChunk(file_path.name, idx, piece, toks))

        df: Counter[str] = Counter()
        total_len = 0
        for ch in chunks:
            total_len += len(ch.tokens)
            for term in set(ch.tokens):
                df[term] += 1

        self._chunks = chunks
        self._doc_names = doc_names
        self._df = df
        self._avg_dl = (total_len / len(chunks)) if chunks else 1.0
        return len(doc_names), len(chunks)

    def search(self, query: str, *, top_k: int = 4, min_score: float = 0.25) -> list[SearchHit]:
        if not self._chunks:
            return []

        q_tokens = tokenize(query)
        if not q_tokens:
            return []

        n_docs = len(self._chunks)
        k1 = 1.5
        b = 0.75
        hits: list[SearchHit] = []

        for ch in self._chunks:
            tf = Counter(ch.tokens)
            dl = len(ch.tokens)
            score = 0.0
            for term in set(q_tokens):
                freq = tf.get(term, 0)
                if freq == 0:
                    continue
                doc_freq = self._df.get(term, 0)
                idf = math.log(1.0 + (n_docs - doc_freq + 0.5) / (doc_freq + 0.5))
                denom = freq + k1 * (1.0 - b + b * (dl / self._avg_dl))
                score += idf * ((freq * (k1 + 1.0)) / denom)
            if score >= min_score:
                hits.append(SearchHit(chunk=ch, score=round(score, 4)))

        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:top_k]
