"""String similarity used by dedup and matching.

Uses rapidfuzz (fast C++) when available — always on desktop. On platforms without a
rapidfuzz build (Android/Chaquopy) a pure-Python implementation of the same two
functions is used. Both return 0–100.
"""
from __future__ import annotations

try:  # pragma: no cover - exercised implicitly on desktop
    from rapidfuzz import fuzz  # type: ignore
    BACKEND = "rapidfuzz"
except ImportError:  # pragma: no cover - Android
    BACKEND = "pure-python"

    def _indel_ratio(a: str, b: str) -> float:
        """Normalised Indel similarity (what rapidfuzz.fuzz.ratio computes): 2*LCS / (len a + len b)."""
        if not a and not b:
            return 100.0
        if not a or not b:
            return 0.0
        if len(a) < len(b):
            a, b = b, a
        prev = [0] * (len(b) + 1)
        for ca in a:
            cur = [0]
            for j, cb in enumerate(b, 1):
                cur.append(prev[j - 1] + 1 if ca == cb else max(prev[j], cur[j - 1]))
            prev = cur
        return 200.0 * prev[-1] / (len(a) + len(b))

    class _Fuzz:
        @staticmethod
        def ratio(a: str, b: str) -> float:
            return _indel_ratio(a or "", b or "")

        @staticmethod
        def token_sort_ratio(a: str, b: str) -> float:
            return _indel_ratio(" ".join(sorted((a or "").split())), " ".join(sorted((b or "").split())))

        @staticmethod
        def token_set_ratio(a: str, b: str) -> float:
            ta, tb = set((a or "").split()), set((b or "").split())
            if not ta or not tb:
                return 0.0
            inter = " ".join(sorted(ta & tb))
            da = " ".join(sorted(ta - tb))
            db = " ".join(sorted(tb - ta))
            if inter and (not da or not db):
                return 100.0  # one token set contains the other
            ca = f"{inter} {da}".strip()
            cb = f"{inter} {db}".strip()
            return max(_indel_ratio(inter, ca), _indel_ratio(inter, cb), _indel_ratio(ca, cb))

    fuzz = _Fuzz()  # type: ignore[assignment]

__all__ = ["fuzz", "BACKEND"]
