"""Text normalisation, word alignment and error-rate helpers."""

from __future__ import annotations

import difflib
import re
import string

_PUNCT = string.punctuation.replace("'", "")
_STRIP = str.maketrans("", "", _PUNCT)

_UNITS = [
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
    "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
    "seventeen", "eighteen", "nineteen",
]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]

FILLERS = {
    "um", "uh", "er", "ah", "erm", "hmm", "mm", "eh", "uhm",
}
HEDGES = {
    "maybe", "perhaps", "probably", "sort", "kind", "like", "just", "actually",
    "basically", "literally", "honestly", "obviously", "stuff", "things", "whatever",
}
DISCOURSE = {
    "you know", "i mean", "kind of", "sort of", "in terms of", "to be honest",
    "at the end of the day", "as i said", "you see",
}
CONNECTIVES = {
    "because", "although", "though", "whereas", "while", "since", "unless",
    "however", "therefore", "moreover", "nevertheless", "which", "that", "if",
    "so", "but", "and then", "in order to", "as a result",
}


def num_to_words(n: int) -> str:
    if n < 0:
        return "minus " + num_to_words(-n)
    if n < 20:
        return _UNITS[n]
    if n < 100:
        tens, unit = divmod(n, 10)
        return _TENS[tens] + ("" if unit == 0 else " " + _UNITS[unit])
    if n < 1000:
        hundreds, rest = divmod(n, 100)
        out = _UNITS[hundreds] + " hundred"
        return out if rest == 0 else out + " " + num_to_words(rest)
    if n < 1_000_000:
        thousands, rest = divmod(n, 1000)
        out = num_to_words(thousands) + " thousand"
        return out if rest == 0 else out + " " + num_to_words(rest)
    return str(n)


def normalise(text: str) -> str:
    text = text.lower().replace("\u2019", "'").replace("\u2018", "'")
    text = re.sub(r"(\d)[,.](\d{3})\b", r"\1\2", text)  # 1,000 -> 1000
    text = re.sub(r"\b(\d+)\b", lambda m: num_to_words(int(m.group(1))), text)
    text = text.translate(_STRIP)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def words(text: str) -> list[str]:
    norm = normalise(text)
    return [w for w in norm.split(" ") if w] if norm else []


def wer(ref: str, hyp: str) -> dict:
    """Word error rate plus substitution/deletion/insertion breakdown."""
    r, h = words(ref), words(hyp)
    if not r:
        return {"wer": 0.0 if not h else 1.0, "ref_len": 0, "hyp_len": len(h),
                "sub": 0, "del": 0, "ins": len(h), "acc": 100.0 if not h else 0.0}
    sm = difflib.SequenceMatcher(None, r, h, autojunk=False)
    sub = dele = ins = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "replace":
            sub += max(i2 - i1, j2 - j1)
        elif tag == "delete":
            dele += i2 - i1
        elif tag == "insert":
            ins += j2 - j1
    err = sub + dele + ins
    rate = err / len(r)
    return {
        "wer": round(rate, 4),
        "ref_len": len(r),
        "hyp_len": len(h),
        "sub": sub,
        "del": dele,
        "ins": ins,
        "acc": round(max(0.0, 1.0 - rate) * 100, 1),
    }


def align(ref: str, hyp: str) -> list[dict]:
    """Token-level diff for UI highlighting: [{op, ref, hyp}]."""
    r, h = words(ref), words(hyp)
    sm = difflib.SequenceMatcher(None, r, h, autojunk=False)
    out: list[dict] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                out.append({"op": "same", "ref": r[i1 + k], "hyp": h[j1 + k]})
        elif tag == "replace":
            span_r, span_h = r[i1:i2], h[j1:j2]
            for k in range(max(len(span_r), len(span_h))):
                out.append({
                    "op": "sub",
                    "ref": span_r[k] if k < len(span_r) else None,
                    "hyp": span_h[k] if k < len(span_h) else None,
                })
        elif tag == "delete":
            for k in range(i1, i2):
                out.append({"op": "miss", "ref": r[k], "hyp": None})
        elif tag == "insert":
            for k in range(j1, j2):
                out.append({"op": "extra", "ref": None, "hyp": h[k]})
    return out


def count_phrases(text: str, phrases: set[str]) -> int:
    norm = " " + normalise(text) + " "
    return sum(norm.count(" " + p + " ") for p in phrases if p)


def filler_hits(text: str) -> list[str]:
    return [w for w in words(text) if w in FILLERS]


def hedge_hits(text: str) -> list[str]:
    norm = normalise(text)
    hits = [w for w in norm.split() if w in HEDGES]
    hits += [p for p in DISCOURSE if f" {p} " in f" {norm} "]
    return hits


def repeated_ngrams(text: str, n: int = 2, minimum: int = 2) -> list[str]:
    toks = words(text)
    seen: dict[str, int] = {}
    for i in range(len(toks) - n + 1):
        gram = " ".join(toks[i:i + n])
        seen[gram] = seen.get(gram, 0) + 1
    return [g for g, c in seen.items() if c >= minimum]


def sentence_split(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p for p in parts if p.strip()]
