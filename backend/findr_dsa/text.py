"""Text helpers for keyword search: normalising, tokenising, synonyms, typo tolerance, and claim matching."""
from __future__ import annotations

import re
import unicodedata
from typing import Dict, Iterable, List

from .structures import HashTable

STOPWORDS = {
    "a", "an", "the", "of", "and", "or", "with", "my", "me", "at", "in", "on", "to",
    "for", "is", "it", "its", "was", "has", "have", "near", "this", "that", "some",
}
CLAIM_STOPWORDS = {"the", "and", "with", "has", "have", "there", "this", "that", "its", "for", "are", "was", "from", "near", "some"}
MATCH_STOPWORDS = {"lost", "found", "missing", "please", "item", "thing", "color", "colour"}

SYN_GROUPS = [
    ["umbrella", "payong", "parasol"],
    ["phone", "cellphone", "mobile", "smartphone", "iphone", "android", "cp", "samsung"],
    ["wallet", "purse", "billfold", "pitaka", "cardholder"],
    ["bag", "backpack", "bagpack", "knapsack", "sling", "tote", "satchel", "handbag"],
    ["bottle", "tumbler", "flask", "hydroflask", "hydro", "canteen"],
    ["earbuds", "earphones", "airpods", "earpods", "headphones", "headset"],
    ["id", "identification", "lanyard"],
    ["key", "keys", "susi", "keychain", "keyring"],
    ["laptop", "macbook", "chromebook", "notebookpc"],
    ["charger", "cable", "adapter", "powerbank"],
    ["jacket", "hoodie", "sweater", "jumper", "cardigan", "coat", "raincoat"],
    ["glasses", "eyeglasses", "spectacles", "specs", "salamin"],
    ["calculator", "calc", "casio"],
    ["book", "textbook", "notebook", "reviewer"],
    ["pen", "ballpen", "pencil", "marker"],
    ["watch", "wristwatch", "smartwatch"],
]


def stem(word: str) -> str:
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


_SYN_TABLE = HashTable(128)
for _idx, _grp in enumerate(SYN_GROUPS):
    for _w in _grp:
        _SYN_TABLE.set(_w, _idx)
        _SYN_TABLE.set(stem(_w), _idx)


def syn_group(word: str):
    g = _SYN_TABLE.get(word)
    return g if g is not None else _SYN_TABLE.get(stem(word))


def canon(token: str) -> str:
    g = syn_group(token)
    return stem(token) if g is None else f"g{g}"


def with_synonyms(tokens: Iterable[str]) -> List[str]:
    out = list(dict.fromkeys(tokens))
    seen = set(out)
    for t in list(out):
        g = syn_group(t)
        if g is not None:
            for w in SYN_GROUPS[g]:
                if w not in seen:
                    seen.add(w)
                    out.append(w)
    return out


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9 ]+", " ", text.lower()).strip()


def tokenize(text: str) -> List[str]:
    return [t for t in normalize(text).split() if t]


def clean_tokens(text: str) -> List[str]:
    """Tokens without stopwords and one-letter noise."""
    return [t for t in tokenize(text) if t not in STOPWORDS and len(t) > 1]


def levenshtein(a: str, b: str) -> int:
    """Edit distance by dynamic programming: O(len(a) * len(b)) time, O(len(b)) space."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def word_similarity(a: str, b: str) -> float:
    """1.0 for identical words, falling toward 0 as the edit distance grows."""
    longest = max(len(a), len(b))
    return 1.0 if longest == 0 else 1 - levenshtein(a, b) / longest


def claim_match(secret: str, claimed: str) -> Dict[str, object]:
    """Compare an owner's private description against security's secret note using Levenshtein DP."""
    sec = [t for t in dict.fromkeys(tokenize(secret)) if len(t) > 2 and t not in CLAIM_STOPWORDS]
    cl = tokenize(claimed)
    if not sec:
        return {"score": 0.0, "matched": [], "missed": []}
    matched: List[str] = []
    missed: List[str] = []
    for s in sec:
        ok = any(c == s or (len(s) > 3 and word_similarity(c, s) >= 0.75) for c in cl)
        (matched if ok else missed).append(s)
    return {"score": len(matched) / len(sec), "matched": matched, "missed": missed}
