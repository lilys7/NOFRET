"""deterministic normalization of spoken guitar references."""

import re
from dataclasses import dataclass

from app.music.tuning import STRING_COUNT, Tuning, strings_with_pitch_class

ORDINALS = {
    "first": 1,
    "1st": 1,
    "one": 1,
    "second": 2,
    "2nd": 2,
    "two": 2,
    "third": 3,
    "3rd": 3,
    "three": 3,
    "fourth": 4,
    "4th": 4,
    "four": 4,
    "fifth": 5,
    "5th": 5,
    "five": 5,
    "sixth": 6,
    "6th": 6,
    "six": 6,
    "seventh": 7,
    "7th": 7,
    "seven": 7,
    "eighth": 8,
    "8th": 8,
    "eight": 8,
    "ninth": 9,
    "9th": 9,
    "nine": 9,
    "tenth": 10,
    "10th": 10,
    "ten": 10,
    "eleventh": 11,
    "11th": 11,
    "eleven": 11,
    "twelfth": 12,
    "12th": 12,
    "twelve": 12,
}


def ordinal_to_int(token: str) -> int | None:
    token = token.lower().strip()
    if token.isdigit():
        return int(token)
    return ORDINALS.get(token)


@dataclass(frozen=True)
class StringRef:
    numbers: tuple[int, ...]
    ambiguous: bool
    reason: str = ""


_UNKNOWN = StringRef((), True, "unrecognized string reference")


def normalize_string_reference(text: str, tuning: Tuning) -> StringRef:
    """map phrases like 'high e', 'third string', 'g string' to string numbers (1 = highest)."""
    t = re.sub(r"\s+", " ", text.lower().strip())
    t = t.removeprefix("the ").removesuffix(" string").removesuffix(" strings").strip()

    if t in {"thinnest", "skinniest", "highest", "high", "smallest"}:
        return StringRef((1,), False)
    if t in {"thickest", "fattest", "lowest", "low", "biggest", "heaviest"}:
        return StringRef((STRING_COUNT,), False)
    if t in {"top", "bottom"}:
        # "top" can mean physically top (string 6) or highest pitch (string 1)
        order = (STRING_COUNT, 1) if t == "top" else (1, STRING_COUNT)
        return StringRef(order, True, f"'{t} string' is ambiguous")

    m = re.fullmatch(r"(?:string )?(?:number )?(\w+)", t)
    if m:
        n = ordinal_to_int(m.group(1))
        if n is not None:
            return StringRef((n,), False) if 1 <= n <= STRING_COUNT else _UNKNOWN

    m = re.fullmatch(r"(high|low)? ?([a-g])( ?(?:sharp|flat|#|b))?", t)
    if m:
        register, letter, accidental = m.groups()
        name = letter.upper()
        if accidental:
            name += "#" if "sharp" in accidental or "#" in accidental else "b"
        matches = strings_with_pitch_class(tuning, name)
        if not matches:
            return StringRef((), True, f"no open {name} string in {tuning.name}")
        if register == "high":
            return StringRef((min(matches),), False)
        if register == "low":
            return StringRef((max(matches),), False)
        if len(matches) == 1:
            return StringRef((matches[0],), False)
        return StringRef(tuple(matches), True, f"{len(matches)} strings are tuned to {name}")
    return _UNKNOWN
