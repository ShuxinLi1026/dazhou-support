"""按标题和正文的 Jaccard 相似度检索知识文档。"""

import re
from threading import Lock
from typing import TypedDict

from app.data.base import KnowledgeDoc
from app.data.config import get_data_provider


class SearchResult(TypedDict):
    documents: list[list[str]]
    metadatas: list[list[dict[str, str]]]
    distances: list[list[float]]


_documents: tuple[KnowledgeDoc, ...] | None = None
_documents_lock = Lock()
_tokens = re.compile(r"[a-z]+|[一-鿿]")


def _load_docs() -> tuple[KnowledgeDoc, ...]:
    global _documents
    with _documents_lock:
        if _documents is None:
            _documents = tuple(get_data_provider().get_all_knowledge_docs())
        return _documents


def _tokenize(text: str) -> set[str]:
    return set(_tokens.findall(text.lower()))


def _similarity(query: set[str], document: KnowledgeDoc) -> float:
    if not query:
        return 0
    terms = _tokenize(f"{document.title} {document.content}")
    return len(query & terms) / len(query | terms)


class _KnowledgeBase:
    def query(self, query_texts: str | list[str], n_results: int = 3) -> SearchResult:
        question = query_texts[0] if isinstance(query_texts, list) else query_texts
        query_tokens = _tokenize(question)
        scored = [(_similarity(query_tokens, document), document) for document in _load_docs()]
        top = sorted(scored, key=lambda match: match[0], reverse=True)[:n_results]
        return {
            "documents": [[document.content for _, document in top]],
            "metadatas": [[{"source": document.title} for _, document in top]],
            "distances": [[1 - score for score, _ in top]],
        }


def get_vector_store() -> _KnowledgeBase:
    return _KnowledgeBase()
