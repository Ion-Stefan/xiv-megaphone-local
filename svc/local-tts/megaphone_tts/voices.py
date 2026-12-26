"""Voice library and speaker -> voice resolution.

A *voice* is one reference clip plus its transcript; the engine clones it.
The roster groups clips into:

* ``named`` voices, bound to specific speakers (Alphinaud, Y'shtola, ...);
* ``pool`` voices, several variants for a race/gender or creature archetype.
  An NPC is pinned to one variant by a stable hash of its name, so the same
  NPC always sounds the same while a crowd of Hyur men does not share a voice.

Resolution order for a request (first hit wins):

1. the preset's voice override for that exact speaker
2. a named voice or a ``rules.json`` name pattern / ModelChara id
3. the preset's ``male`` / ``female`` fallback override
4. body type (child or teenager / elderly) pool
5. race + gender pool
6. gender-only pool (Hyur, the most common race)
7. the preset's ``default`` override, then the narrator
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("megaphone.voices")

AUDIO_EXTS = (".wav", ".flac", ".mp3", ".ogg")

_RACE_ALIASES = {
    "hyur": "hyur", "hyuran": "hyur", "hume": "hyur", "midlander": "hyur", "highlander": "hyur",
    "elezen": "elezen", "wildwood": "elezen", "duskwight": "elezen",
    "lalafell": "lalafell", "plainsfolk": "lalafell", "dunesfolk": "lalafell",
    "miqo'te": "miqo'te", "miqote": "miqo'te", "miqo te": "miqo'te",
    "roegadyn": "roegadyn", "sea wolf": "roegadyn", "hellsguard": "roegadyn",
    "au ra": "au ra", "aura": "au ra", "ao ra": "au ra", "raen": "au ra", "xaela": "au ra",
    "viera": "viera", "rava": "viera", "veena": "viera",
    "hrothgar": "hrothgar", "helions": "hrothgar", "the lost": "hrothgar",
    # Japanese client names
    "\u30d2\u30e5\u30fc\u30e9\u30f3": "hyur", "\u30a8\u30ec\u30bc\u30f3": "elezen", "\u30e9\u30e9\u30d5\u30a7\u30eb": "lalafell",
    "\u30df\u30b3\u30c3\u30c6": "miqo'te", "\u30eb\u30ac\u30c7\u30a3\u30f3": "roegadyn", "\u30a2\u30a6\u30e9": "au ra",
    "\u30f4\u30a3\u30a8\u30e9": "viera", "\u30ed\u30b9\u30ac\u30eb": "hrothgar",
}
_GENDER_ALIASES = {
    "male": "male", "m": "male", "man": "male", "masculine": "male",
    "female": "female", "f": "female", "woman": "female", "feminine": "female",
}
# What the game plugin sends as BodyType. TextToTalk says "Youth" for the game's child
# body, which children and teenagers alike have, and "Elder" for the old.
_BODY_ALIASES = {
    "child": "child", "youth": "child", "young": "child", "kid": "child", "teen": "child", "teenager": "child",
    "elderly": "elder", "elder": "elder", "old": "elder",
}
_HONORIFICS = re.compile(
    r"^(?:ser|lord|lady|master|mistress|captain|commander|admiral|general|inspector|"
    r"the|archon|professor|doctor|elder|chief|sultana|ambassador|"
    r"count|countess|archbishop|king|queen|prince|princess|emperor|empress)\s+", re.I)


def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def norm_name(value: str | None) -> str:
    """Canonical form used for every name comparison."""
    if not value:
        return ""
    s = _strip_accents(value).lower().replace("\u2019", "'").replace("`", "'")
    return re.sub(r"\s+", " ", s).strip()


def norm_race(value: str | None) -> str | None:
    n = norm_name(value)
    if not n or n in ("unknown", "none"):
        return None
    if n in _RACE_ALIASES:
        return _RACE_ALIASES[n]
    for alias, canon in _RACE_ALIASES.items():
        if n.startswith(alias):
            return canon
    return None


def norm_gender(value: str | None) -> str | None:
    return _GENDER_ALIASES.get(norm_name(value))


#: Clips uploaded from the app: voices/uploads/<voice id>.wav takes that voice's place.
UPLOADS = "uploads"
VOICE_ID = re.compile(r"^([a-z0-9]+(?:_[a-z0-9]+)*)_([1-9])$")


def encoded_path(clip: Path) -> Path:
    """Where tools/encode_voices.py stores a clip's speaker embedding and codec frames."""
    return clip.parent.parent / "encoded" / f"{clip.parent.name}__{clip.stem}.safetensors"


@dataclass(frozen=True)
class Voice:
    """One clonable reference clip."""
    id: str                 # e.g. "hyur_m_2", "alphinaud_1", "custom:bob"
    path: Path
    transcript: str
    group: str              # roster id ("hyur_m") or "custom"
    kind: str               # "pool" | "named" | "custom"
    #: "clip" for a reference recording; "standin" for a voice bundled with the model,
    #: used for roster entries that have no recording yet; "upload" for a clip the
    #: user put in its place from the app.
    source: str = "clip"
    #: For an upload: the source of the voice it took the place of ("" if it is an extra one).
    replaces: str = ""


@dataclass
class Resolution:
    voice: Voice
    reason: str


@dataclass
class _Rule:
    pattern: re.Pattern
    voice: str


@dataclass
class VoiceLibrary:
    root: Path
    voices: dict[str, Voice] = field(default_factory=dict)        # id -> Voice
    groups: dict[str, list[Voice]] = field(default_factory=dict)   # roster id -> variants
    speakers: dict[str, str] = field(default_factory=dict)         # speaker name -> group id
    race_pools: dict[tuple[str, str], str] = field(default_factory=dict)
    archetypes: dict[tuple[str, str | None], str] = field(default_factory=dict)
    primary: dict[str, int] = field(default_factory=dict)
    rules: list[_Rule] = field(default_factory=list)
    model_chara: dict[int, str] = field(default_factory=dict)
    #: What the roster says about each group, for listings: race, gender, archetype, borrow.
    meta: dict[str, dict] = field(default_factory=dict)
    default_group: str = "narrator"

    # ------------------------------------------------------------------ load
    @classmethod
    def load(cls, root: Path, standins: dict[str, dict] | None = None) -> "VoiceLibrary":
        """Reads the roster, the clips and the rules.

        `standins` (name -> {"path", "gender", ...}, e.g. the voices shipped with the
        model) fill in for roster entries that have no clip yet, so every speaker
        still gets a stable, gender-appropriate voice before any are recorded.
        """
        lib = cls(root=root)
        roster_path = root / "roster.json"
        roster = json.loads(roster_path.read_text("utf-8")) if roster_path.exists() else {"voices": []}
        audio_dir = root / "audio"
        picks_path = root / "standins.json"
        picks = json.loads(picks_path.read_text("utf-8")) if picks_path.exists() else {}
        entries = roster.get("voices", [])
        has_clip = {e["id"] for e in entries
                    if any((audio_dir / f"{e['id']}_{n}{ext}").exists() for n in range(1, 4) for ext in AUDIO_EXTS)}
        # entries without clips of their own that borrow another entry's go last, so the lender is loaded
        entries = sorted(entries, key=lambda e: e["id"] not in has_clip and e.get("borrow") in has_clip)
        for entry in entries:
            gid = entry["id"]
            variants: list[Voice] = []
            for n in range(1, 10):
                clip = next((audio_dir / f"{gid}_{n}{ext}" for ext in AUDIO_EXTS
                             if (audio_dir / f"{gid}_{n}{ext}").exists()), None)
                if clip is None:
                    if n > 3:
                        break
                    continue
                txt = clip.with_suffix(".txt")
                transcript = txt.read_text("utf-8").strip() if txt.exists() else entry["text"]
                variants.append(Voice(f"{gid}_{n}", clip, transcript, gid, entry.get("kind", "pool")))
            if not variants and entry.get("borrow") in lib.groups:
                variants = [Voice(f"{gid}_{i + 1}", v.path, v.transcript, gid, entry.get("kind", "pool"), v.source)
                            for i, v in enumerate(lib.groups[entry["borrow"]])]
            if not variants and standins:
                variants = cls._standins_for(entry, standins, picks)
            # Clips uploaded from the app take a voice's place, or add one to the group.
            for n in range(1, 10):
                clip = next((root / UPLOADS / f"{gid}_{n}{ext}" for ext in AUDIO_EXTS
                             if (root / UPLOADS / f"{gid}_{n}{ext}").exists()), None)
                if clip is None:
                    continue
                at = next((i for i, v in enumerate(variants) if v.id == f"{gid}_{n}"), None)
                mine = Voice(f"{gid}_{n}", clip, "", gid, entry.get("kind", "pool"), "upload",
                             variants[at].source if at is not None else "")
                if at is None:
                    variants.append(mine)
                else:
                    variants[at] = mine
            if not variants:
                continue
            lib.groups[gid] = variants
            lib.meta[gid] = {k: entry[k] for k in ("race", "gender", "archetype", "borrow") if entry.get(k)}
            lib.primary[gid] = max(0, min(int(entry.get("primary", 1)) - 1, len(variants) - 1))
            for v in variants:
                lib.voices[v.id] = v
            for name in entry.get("speakers", []):
                lib.speakers[norm_name(name)] = gid
            if entry.get("race") and entry.get("gender"):
                lib.race_pools[(norm_race(entry["race"]) or entry["race"], entry["gender"])] = gid
            if entry.get("archetype"):
                lib.archetypes[(entry["archetype"], entry.get("gender"))] = gid

        # Drop-in clips: voices/custom/<name>.wav (+ <name>.txt transcript).
        custom = root / "custom"
        own: set[str] = set()
        if custom.is_dir():
            for clip in sorted(custom.iterdir()):
                if clip.suffix.lower() not in AUDIO_EXTS:
                    continue
                txt = clip.with_suffix(".txt")
                if not txt.exists():
                    log.warning("custom voice %s has no transcript (%s); skipped", clip.name, txt.name)
                    continue
                name = norm_name(clip.stem)
                # A roster entry may have the same id as the speaker's name; keep the two apart.
                gid = name if all(x.kind == "custom" for x in lib.groups.get(name, [])) else f"custom:{name}"
                v = Voice(f"custom:{name}", clip, txt.read_text("utf-8").strip(), gid, "custom")
                lib.voices[v.id] = v
                lib.groups.setdefault(gid, []).append(v)
                lib.primary.setdefault(gid, 0)
                lib.speakers[name] = v.id       # a recording of your own for a speaker beats the roster's choice
                own.add(name)

        rules_path = root / "rules.json"
        if rules_path.exists():
            data = json.loads(rules_path.read_text("utf-8"))
            for r in data.get("name_patterns", []):
                try:
                    lib.rules.append(_Rule(re.compile(r["pattern"], re.I), r["voice"]))
                except re.error as e:
                    log.warning("bad pattern %r in rules.json: %s", r.get("pattern"), e)
            for name, voice in data.get("speakers", {}).items():
                if norm_name(name) not in own:  # ... and the rules' choice
                    lib.speakers[norm_name(name)] = voice
            for mid, voice in data.get("model_chara", {}).items():
                try:
                    lib.model_chara[int(mid)] = voice
                except ValueError:
                    log.warning("model_chara key %r in rules.json is not a number", mid)
            lib.default_group = data.get("default", lib.default_group)
        if lib.default_group not in lib.groups and lib.groups:
            lib.default_group = "hyur_m" if "hyur_m" in lib.groups else next(iter(lib.groups))
        return lib

    @staticmethod
    def _entry_gender(entry: dict) -> str | None:
        if entry.get("gender"):
            return entry["gender"]
        d = " " + entry.get("voice_description", "").lower() + " "
        female = any(w in d for w in (" woman", " girl", " female", " lady", " matron", " grandmother"))
        male = any(w in d for w in (" man ", " man,", " boy", " male", " gentleman", " grandfather"))
        return "female" if female and not male else "male" if male and not female else None

    @classmethod
    def _standins_for(cls, entry: dict, standins: dict[str, dict], picks: dict) -> list[Voice]:
        gid, kind = entry["id"], entry.get("kind", "pool")
        names = [n for n in picks.get("groups", {}).get(gid, []) if n in standins]
        if not names:
            gender = cls._entry_gender(entry)
            pool = [n for n in picks.get("by_gender", {}).get(gender or "", []) if n in standins]
            if not pool:
                pool = sorted(n for n, info in standins.items() if gender is None or info.get("gender") == gender)
            if not pool:
                pool = sorted(standins)
            if not pool:
                return []
            start = int.from_bytes(hashlib.blake2s(gid.encode(), digest_size=4).digest(), "big")
            count = 1 if kind == "named" else min(3, len(pool))
            names = [pool[(start + i * 5) % len(pool)] for i in range(count)]
            names = list(dict.fromkeys(names))
        return [Voice(f"{gid}_{i + 1}", Path(standins[n]["path"]), "", gid, kind, "standin")
                for i, n in enumerate(names)]

    # --------------------------------------------------------------- helpers
    def __len__(self) -> int:
        return len(self.voices)

    @staticmethod
    def _pick(variants: list[Voice], key: str) -> Voice:
        if len(variants) == 1 or not key:
            return variants[0]
        h = int.from_bytes(hashlib.blake2s(key.encode("utf-8"), digest_size=4).digest(), "big")
        return variants[h % len(variants)]

    def lookup(self, name: str | None, speaker_key: str = "") -> Voice | None:
        """Find a voice by anything a user might type: variant id, group id, speaker name."""
        n = norm_name(name)
        if not n:
            return None
        key = n.replace(" ", "_").replace("-", "_").replace("'", "")
        for cand in (n, key, f"custom:{n}"):
            if cand in self.voices:
                return self.voices[cand]
        for cand in (n, key):
            if cand in self.groups:
                variants = self.groups[cand]
                if variants[0].kind == "named":
                    return variants[self.primary.get(cand, 0)]
                return self._pick(variants, speaker_key)
        gid = self.speakers.get(n)
        if gid and gid in self.groups:
            return self.groups[gid][self.primary.get(gid, 0)]
        return None

    def _group_voice(self, gid: str | None, speaker_key: str) -> Voice | None:
        if not gid:
            return None
        if gid in self.voices:
            return self.voices[gid]
        variants = self.groups.get(gid)
        if not variants:
            return None
        if variants[0].kind == "named":
            return variants[self.primary.get(gid, 0)]
        return self._pick(variants, speaker_key)

    # --------------------------------------------------------------- resolve
    def resolve(
        self,
        *,
        speaker: str | None = None,
        race: str | None = None,
        gender: str | None = None,
        body_type: str | None = None,
        model_chara_id: int | None = None,
        overrides: dict[str, str] | None = None,
    ) -> Resolution:
        if not self.voices:
            raise LookupError("voice library is empty")
        name = norm_name(speaker)
        bare = _HONORIFICS.sub("", name)
        g = norm_gender(gender)
        r = norm_race(race)
        ov = {norm_name(k): v for k, v in (overrides or {}).items() if k and v}

        # 1. explicit per-speaker override from the active preset
        for key in (name, bare):
            if key and key in ov:
                v = self.lookup(ov[key], name)
                if v:
                    return Resolution(v, f"override:{key}")
                log.warning("override for %r names unknown voice %r", key, ov[key])

        # 2. named characters, rules.json patterns, ModelChara ids
        for key in (name, bare, bare.split(" ")[0] if " " in bare else ""):
            gid = self.speakers.get(key) if key else None
            v = self._group_voice(gid, name)
            if v:
                return Resolution(v, f"named:{key}")
        if name:
            for rule in self.rules:
                if rule.pattern.search(name):
                    v = self._group_voice(rule.voice, name) or self.lookup(rule.voice, name)
                    if v:
                        return Resolution(v, f"rule:{rule.pattern.pattern}")
        if model_chara_id is not None and model_chara_id in self.model_chara:
            v = self._group_voice(self.model_chara[model_chara_id], name)
            if v:
                return Resolution(v, f"model_chara:{model_chara_id}")

        # 3. preset fallback for the gender
        if g and g in ov:
            v = self.lookup(ov[g], name)
            if v:
                return Resolution(v, f"override:{g}")

        # 4. body type, 5. race + gender, 6. gender only
        body = _BODY_ALIASES.get(norm_name(body_type))
        if body:
            gid = self.archetypes.get((body, g)) or self.archetypes.get((body, "male" if g != "female" else "female"))
            v = self._group_voice(gid, name)
            if v:
                return Resolution(v, f"body:{body}")
        if r and g:
            v = self._group_voice(self.race_pools.get((r, g)), name)
            if v:
                return Resolution(v, f"race:{r}/{g}")
        if r and not g:
            # Unknown gender: let the name decide, so it is at least stable.
            pick = "male" if (hashlib.blake2s(name.encode(), digest_size=1).digest()[0] & 1) else "female"
            v = self._group_voice(self.race_pools.get((r, pick)), name)
            if v:
                return Resolution(v, f"race:{r}/{pick}?")
        if g:
            v = self._group_voice(self.race_pools.get(("hyur", g)), name)
            if v:
                return Resolution(v, f"gender:{g}")

        # 7. defaults
        if "default" in ov:
            v = self.lookup(ov["default"], name)
            if v:
                return Resolution(v, "override:default")
        v = self._group_voice(self.default_group, name) or next(iter(self.voices.values()))
        return Resolution(v, "default")
