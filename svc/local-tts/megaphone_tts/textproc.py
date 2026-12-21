"""Text clean-up and chunking for game dialogue.

Two jobs:

* ``normalize`` turns a raw dialogue line into something a TTS front-end reads
  well (no stray markup, sane punctuation, spoken-out symbols).
* ``chunk`` splits the line into synthesis units. The model synthesises a whole
  unit before any of it can be played, so the *first* unit is kept short: that
  is what bounds time-to-first-audio. Later units are full sentences, which
  keeps prosody natural, and they are generated while the first one plays.
"""

from __future__ import annotations

import re
import unicodedata

# Characters the game uses that mean "pause" or are purely decorative.
_DASHES = dict.fromkeys(map(ord, "\u2012\u2013\u2014\u2015\u2500\u2501\u30fc\uff0d"), " \u2014 ")
_QUOTES = {
    ord("\u2018"): "'", ord("\u2019"): "'", ord("\u201a"): "'", ord("\u201b"): "'",
    ord("\u201c"): '"', ord("\u201d"): '"', ord("\u201e"): '"', ord("\u00ab"): '"', ord("\u00bb"): '"',
    ord("\u300c"): '"', ord("\u300d"): '"', ord("\u300e"): '"', ord("\u300f"): '"',
}
_MISC = {
    ord("\u2026"): "...", ord("\u00a0"): " ", ord("\u3000"): " ", ord("\u200b"): None, ord("\ufeff"): None,
    ord("\u266a"): None, ord("\u266b"): None, ord("\u2605"): None, ord("\u2606"): None,
    ord("\u2764"): None, ord("\u2661"): None, ord("\u2665"): None, ord("\ue03c"): None,
}

_TAG = re.compile(r"<[^<>]{0,40}>")             # <sigh>, <hic>, leftover markup
_PUA = re.compile(r"[\ue000-\uf8ff]")           # game glyphs (private-use area)
_BRACKETED = re.compile(r"[\[\(\{]([^\]\)\}]{0,60})[\]\)\}]")
_MULTI_PUNCT = re.compile(r"([!?])\1{1,}")
_INTERROBANG = re.compile(r"[!?]{2,}")
_ELLIPSIS = re.compile(r"\.{2,}")
_SPACES = re.compile(r"\s+")
_STUTTER = re.compile(r"\b((?:[A-Za-z]{1,2}-)+)([A-Za-z]+)")
_URL = re.compile(r"https?://\S+|www\.\S+")
_SPACE_BEFORE_PUNCT = re.compile(r"\s+([,.;:!?])")
_SPEAKABLE = re.compile(r"[A-Za-z0-9\u00c0-\u024f\u3040-\u30ff\u4e00-\u9fff]")

_SYMBOLS = {
    "&": " and ", "%": " percent", "+": " plus ", "=": " equals ", "@": " at ",
    "#": " number ", "~": " ", "*": " ", "_": " ", "|": " ", "\\": " ", "/": " ", "^": " ",
}

_ABBREVIATIONS = [
    (re.compile(r"\bHP\b"), "H P"), (re.compile(r"\bMP\b"), "M P"), (re.compile(r"\bTP\b"), "T P"),
    (re.compile(r"\bFC\b"), "free company"), (re.compile(r"\bLS\b"), "linkshell"),
    (re.compile(r"\bNPC\b"), "N P C"), (re.compile(r"\bDPS\b"), "D P S"),
    (re.compile(r"\bMSQ\b"), "M S Q"), (re.compile(r"\bPvP\b"), "P V P"),
    (re.compile(r"\bLv\.?\s*(\d+)\b", re.I), r"level \1"),
    (re.compile(r"\bi(\d{2,3})\b"), r"item level \1"),
    (re.compile(r"\bgil\b", re.I), "gil"),
]

# Chat shorthand players actually type. Only applied to player chat, not NPC lines.
_CHAT_SLANG = [
    (re.compile(r"\bo/"), "hello"), (re.compile(r"\\o\b"), "hello"),
    (re.compile(r"\bgg\b", re.I), "good game"), (re.compile(r"\bty\b", re.I), "thank you"),
    (re.compile(r"\btyfp\b", re.I), "thank you for the party"),
    (re.compile(r"\bbrb\b", re.I), "be right back"), (re.compile(r"\bafk\b", re.I), "A F K"),
    (re.compile(r"\bomw\b", re.I), "on my way"), (re.compile(r"\bidk\b", re.I), "I don't know"),
    (re.compile(r"\bnp\b", re.I), "no problem"), (re.compile(r"\bthx\b", re.I), "thanks"),
    (re.compile(r"\bpls\b|\bplz\b", re.I), "please"), (re.compile(r"\blol\b", re.I), "L O L"),
    (re.compile(r"\bw+\b"), "ha ha"),
]

# Faces typed in chat (":)", ";D", "xD", "^^", "<3", "T_T"): not words, so not spoken.
# A colon after a digit is a ratio or a time ("2:3"), never a face.
_EMOTICON = re.compile(
    r"(?:(?<![\d:;=])[:;=][-'^o]?[)(\]\[DPpOo3/\\|*]+"
    r"|(?<!\S)(?:[xX]D+|\^[_.-]?\^|<3+|[Tt;]_+[Tt;]|>[_.]+<|-_+-|[oO]_+[oO]))"
    r"(?=$|[\s.,!?])")

_ROMAN = {"II": "two", "III": "three", "IV": "four", "VI": "six", "VII": "seven", "VIII": "eight",
          "IX": "nine", "XI": "eleven", "XII": "twelve", "XIII": "thirteen", "XIV": "fourteen",
          "XV": "fifteen", "XVI": "sixteen"}
_ROMAN_RE = re.compile(r"\b(" + "|".join(sorted(_ROMAN, key=len, reverse=True)) + r")\b")


def _destutter(t: str) -> str:
    """Collapse stutters ("W-w-what" -> "What", "Th-thank" -> "Thank").

    A run of one- or two-letter fragments is a stutter only when each fragment
    is a prefix of the word that follows, so "T-shirt" and "X-ray" survive.
    """
    def fix(m: re.Match) -> str:
        fragments = m.group(1).rstrip("-").split("-")
        word = m.group(2)
        if not all(word.lower().startswith(f.lower()) for f in fragments):
            return m.group(0)
        return word[0].upper() + word[1:] if fragments[0][0].isupper() else word
    return _STUTTER.sub(fix, t)


def normalize(text: str, *, chat: bool = False) -> str:
    """Return ``text`` cleaned for speech. Empty string means "nothing to say"."""
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", text)
    t = t.translate(_MISC).translate(_QUOTES).translate(_DASHES)
    t = _PUA.sub("", t)
    t = _URL.sub(" link ", t)
    t = _TAG.sub(" ", t)
    t = _BRACKETED.sub(r" \1 ", t)
    t = _destutter(t)
    if chat:
        t = _EMOTICON.sub(" ", t)
        for pat, rep in _CHAT_SLANG:
            t = pat.sub(rep, t)
    for pat, rep in _ABBREVIATIONS:
        t = pat.sub(rep, t)
    t = _ROMAN_RE.sub(lambda m: _ROMAN[m.group(1)], t)
    for sym, rep in _SYMBOLS.items():
        if sym in t:
            t = t.replace(sym, rep)
    t = _INTERROBANG.sub(lambda m: "?" if "?" in m.group(0) else "!", t)
    t = _MULTI_PUNCT.sub(r"\1", t)
    t = _ELLIPSIS.sub("...", t)
    t = _SPACES.sub(" ", t).strip()
    t = _SPACE_BEFORE_PUNCT.sub(r"\1", t)
    t = re.sub(r"^[\s,;:\u2014-]+", "", t)
    t = re.sub(r"(\s\u2014\s*)+$", "", t).strip()
    if not _SPEAKABLE.search(t):
        return ""
    return t


# Sentence end: terminal punctuation (optionally followed by closing quotes) then space.
_SENT_SPLIT = re.compile(r"(?<=[.!?])[\"')\]]*(?:\s+|$)|(?<=\.\.\.)\s+")
_CLAUSE_SPLIT = re.compile(r"(?<=[,;:])\s+|\s+\u2014\s+")
_TRAILING_DASH = re.compile(r"\s*\u2014$")
_NO_BREAK_AFTER = re.compile(
    r"\b(?:Mr|Mrs|Ms|Dr|St|Ser|Sr|Jr|Capt|Cmdr|Lt|Col|Gen|Sgt|Prof|vs|etc|No|Mt)\.$", re.I)


def _sentences(text: str) -> list[str]:
    out: list[str] = []
    start = 0
    for m in _SENT_SPLIT.finditer(text):
        piece = text[start:m.end()].strip()
        if not piece:
            continue
        if _NO_BREAK_AFTER.search(piece) and m.end() < len(text):
            continue  # "Ser. Aymeric" style abbreviation: keep going
        out.append(piece)
        start = m.end()
    tail = text[start:].strip()
    if tail:
        out.append(tail)
    return out


def _split_long(piece: str, limit: int) -> list[str]:
    """Break an over-long sentence at clause boundaries, then at spaces."""
    if len(piece) <= limit:
        return [piece]
    parts: list[str] = []
    cur = ""
    for clause in _CLAUSE_SPLIT.split(piece):
        clause = clause.strip()
        if not clause:
            continue
        if cur and len(cur) + 1 + len(clause) > limit:
            parts.append(cur)
            cur = clause
        else:
            cur = f"{cur} {clause}".strip()
    if cur:
        parts.append(cur)
    final: list[str] = []
    for p in parts:
        while len(p) > limit:
            cut = p.rfind(" ", 0, limit)
            cut = cut if cut > limit // 2 else limit
            final.append(p[:cut].strip())
            p = p[cut:].strip()
        if p:
            final.append(p)
    return final


def _first_cut(sentence: str, lo: int, hi: int) -> int | None:
    """Index to cut the opening sentence at a clause boundary within [lo, hi]."""
    best = None
    for m in _CLAUSE_SPLIT.finditer(sentence):
        pos = m.start()
        if pos < lo:
            continue
        if pos > hi:
            break
        best = m.end()
        break  # earliest acceptable boundary gives the fastest first audio
    return best


def _pack(pieces: list[str], limit: int) -> list[str]:
    """Joins sentences into as few units as fit ``limit``, of roughly equal length.

    Each unit is one take by the model, with its own delivery. A line that fits
    is therefore spoken in a single take; a longer one is cut in the middle
    rather than after its first sentence, so no unit is a short afterthought.
    """
    total = sum(len(p) for p in pieces) + len(pieces) - 1
    if total <= limit:
        return [" ".join(pieces)]
    target = total / -(-total // limit)
    units: list[str] = []
    cur = ""
    for piece in pieces:
        joined = f"{cur} {piece}" if cur else piece
        if cur and (len(joined) > limit or len(cur) >= target):
            units.append(cur)
            cur = piece
        else:
            cur = joined
    if cur:
        units.append(cur)
    # A short tail gets its own rushed, differently pitched take: fold it back in.
    if len(units) > 1 and len(units[-1]) < 0.4 * target and len(units[-2]) + 1 + len(units[-1]) <= 1.25 * limit:
        units[-2:] = [f"{units[-2]} {units[-1]}"]
    return units


def chunk(
    text: str,
    *,
    max_chars: int = 220,
    first_max_chars: int = 90,
    first_min_chars: int = 18,
    min_chars: int = 12,
    whole: bool = False,
) -> list[str]:
    """Split normalised ``text`` into synthesis units.

    With ``whole`` the line stays in one unit whenever it fits ``max_chars`` and
    is otherwise cut into a few even parts at sentence ends. That is what a
    streaming engine wants: one take per line keeps volume, pace and tone the
    same from the first sentence to the last.

    Without it, the first unit is at most ``first_max_chars`` when a natural
    boundary exists (for engines that cannot play before a unit is finished);
    tiny fragments ("Hm.", "Oh!") are merged forward so the model never gets a
    unit too short to speak well.
    """
    text = text.strip()
    if not text:
        return []
    units: list[str] = []
    for s in _sentences(text):
        units.extend(_split_long(s, max_chars))
    if not units:
        return []
    if whole:
        return [_TRAILING_DASH.sub(",", u) for u in _pack(units, max_chars)]

    # Keep the opening unit short for fast first audio.
    head = units[0]
    if len(head) > first_max_chars:
        cut = _first_cut(head, first_min_chars, first_max_chars)
        if cut is not None and len(head) - cut >= min_chars:
            units[0:1] = [head[:cut].strip(), head[cut:].strip()]

    # Merge fragments that are too short to synthesise on their own.
    merged: list[str] = []
    for u in units:
        if merged and (len(u) < min_chars or len(merged[-1]) < min_chars) \
                and len(merged[-1]) + 1 + len(u) <= max_chars:
            merged[-1] = f"{merged[-1]} {u}"
        else:
            merged.append(u)
    return [_TRAILING_DASH.sub(",", u) for u in merged]
