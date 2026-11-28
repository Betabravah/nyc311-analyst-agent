"""Keyword retrieval (BM25) over the warehouse documentation.

The corpus is small - a few dozen table, column and glossary entries - so a
dependency-free BM25 index is enough and keeps the eval suite deterministic.
Swapping in embeddings means replacing `Bm25Index` with anything that has the
same `search` method.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

_TOKEN = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    "a an and are as at be by do does for from how in is it of on or that the this to was "
    "what when where which who with many much me show give list".split()
)


def tokenize(text: str) -> list[str]:
    tokens = []
    for token in _TOKEN.findall(text.lower().replace("_", " ")):
        if token in _STOPWORDS:
            continue
        # Crude plural stripping so "complaints" matches "complaint".
        if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
            token = token[:-1]
        tokens.append(token)
    return tokens


@dataclass(frozen=True)
class Doc:
    id: str
    kind: str      # "table", "column" or "glossary"
    title: str
    text: str


class Bm25Index:
    def __init__(self, docs: list[Doc], k1: float = 1.5, b: float = 0.75):
        self.docs = docs
        self.k1, self.b = k1, b
        # The title is counted twice so a title hit outranks a passing mention.
        self._tokens = [tokenize(f"{d.title} {d.title} {d.text}") for d in docs]
        self._tf = [Counter(tokens) for tokens in self._tokens]
        self._avg_len = sum(map(len, self._tokens)) / max(len(docs), 1)
        df = Counter(term for tokens in self._tokens for term in set(tokens))
        n = len(docs)
        self._idf = {term: math.log(1 + (n - freq + 0.5) / (freq + 0.5)) for term, freq in df.items()}

    def search(self, query: str, k: int = 5) -> list[tuple[Doc, float]]:
        terms = tokenize(query)
        scored = []
        for doc, tf, tokens in zip(self.docs, self._tf, self._tokens):
            score = 0.0
            for term in terms:
                freq = tf.get(term, 0)
                if not freq:
                    continue
                norm = freq + self.k1 * (1 - self.b + self.b * len(tokens) / self._avg_len)
                score += self._idf[term] * freq * (self.k1 + 1) / norm
            if score > 0:
                scored.append((doc, score))
        scored.sort(key=lambda pair: (-pair[1], pair[0].id))
        return scored[:k]
