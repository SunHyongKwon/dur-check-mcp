"""Local hybrid name search: BM25 over character and jamo n-grams, fused with RRF, then reranked.

Runs fully in-process on the bundled name list. Same query always gives the same ranking.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict


def ngrams(s: str, n: int) -> list[str]:
    s = f"^{s}$"
    return [s[i:i + n] for i in range(max(1, len(s) - n + 1))]


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.2, b: float = 0.75):
        self.k1, self.b = k1, b
        self.len = [len(d) for d in docs]
        self.avg = sum(self.len) / max(1, len(docs))
        self.post: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for i, d in enumerate(docs):
            for t, c in Counter(d).items():
                self.post[t].append((i, c))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - len(p) + 0.5) / (len(p) + 0.5)) for t, p in self.post.items()}

    def top(self, query: list[str], k: int) -> list[int]:
        score: dict[int, float] = defaultdict(float)
        for t in set(query):
            idf = self.idf.get(t)
            if idf is None:
                continue
            for i, c in self.post[t]:
                score[i] += idf * c * (self.k1 + 1) / (c + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
        return sorted(score, key=lambda i: (-score[i], i))[:k]


def lev(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


class HybridIndex:
    """Candidate search over normalized names. jamo_fn maps a string to its jamo sequence."""

    def __init__(self, targets: list[str], jamo_fn, dist_fn=None, weight=None):
        self.targets = targets
        self.weight = weight or {}
        self.jamo_fn = jamo_fn
        self.dist_fn = dist_fn or lev
        self.tj = [jamo_fn(t) for t in targets]
        self.char = BM25([ngrams(t, 2) + ngrams(t, 3) for t in targets])
        self.jam = BM25([ngrams(j, 3) for j in self.tj])

    def search(self, key: str, k: int = 5, pool: int = 40, rrf_k: int = 60) -> list[tuple[str, float]]:
        if len(key) < 2:
            return []
        qj = self.jamo_fn(key)
        fused: dict[int, float] = defaultdict(float)
        for ranking in (self.char.top(ngrams(key, 2) + ngrams(key, 3), pool), self.jam.top(ngrams(qj, 3), pool)):
            for r, i in enumerate(ranking):
                fused[i] += 1 / (rrf_k + r + 1)
        cand = sorted(fused, key=lambda i: (-fused[i], i))[:pool]
        rer = []
        for i in cand:
            tj = self.tj[i]
            sim = 1 - self.dist_fn(qj, tj) / max(len(qj), len(tj))
            rer.append((self.targets[i], round(sim, 4)))
        rer.sort(key=lambda x: (-x[1], -self.weight.get(x[0], 0), len(x[0]), x[0]))
        return rer[:k]
