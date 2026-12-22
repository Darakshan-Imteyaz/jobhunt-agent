"""Content fingerprints: SimHash (64-bit) and word shingles for near-duplicate text."""
from __future__ import annotations

import hashlib
import re

_TOKEN = re.compile(r"[a-z0-9+#]+")
_STOP = set("a an the and or of to in for with on at by from as is are be we you our your will this that it its".split())


def tokens(text: str) -> list[str]:
    return [t for t in _TOKEN.findall((text or "").lower()) if t not in _STOP and len(t) > 1]


def content_hash(text: str) -> str | None:
    toks = tokens(text)
    if len(toks) < 5:
        return None
    return hashlib.sha1(" ".join(toks).encode()).hexdigest()


def _h64(s: str) -> int:
    return int.from_bytes(hashlib.blake2b(s.encode(), digest_size=8).digest(), "big")


def simhash(text: str) -> str | None:
    toks = tokens(text)
    if len(toks) < 8:
        return None
    feats = [" ".join(toks[i:i + 3]) for i in range(len(toks) - 2)]
    v = [0] * 64
    for f in feats:
        h = _h64(f)
        for i in range(64):
            v[i] += 1 if (h >> i) & 1 else -1
    out = 0
    for i in range(64):
        if v[i] > 0:
            out |= 1 << i
    return f"{out:016x}"


def hamming(a: str | None, b: str | None) -> int | None:
    if not a or not b:
        return None
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def shingles(text: str, k: int = 4) -> set[int]:
    toks = tokens(text)
    if len(toks) < k:
        return {_h64(" ".join(toks))} if toks else set()
    return {_h64(" ".join(toks[i:i + k])) for i in range(len(toks) - k + 1)}


def text_similarity(a: str, b: str) -> float | None:
    """Containment-aware similarity in [0,1]; None if either text is too short to judge.

    Aggregators often truncate descriptions, so we use the containment of the shorter
    text inside the longer one rather than plain Jaccard.
    """
    sa, sb = shingles(a), shingles(b)
    if len(sa) < 10 or len(sb) < 10:
        return None
    inter = len(sa & sb)
    small = min(len(sa), len(sb))
    return inter / small if small else None
