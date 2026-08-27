from __future__ import annotations

import re
import string
from difflib import SequenceMatcher


STREET_REPLACEMENTS = {
    "street": "st",
    "st.": "st",
    "road": "rd",
    "rd.": "rd",
    "avenue": "ave",
    "ave.": "ave",
    "boulevard": "blvd",
    "blvd.": "blvd",
    "drive": "dr",
    "dr.": "dr",
    "lane": "ln",
    "ln.": "ln",
    "north": "n",
    "south": "s",
    "east": "e",
    "west": "w",
    "northwest": "nw",
    "northeast": "ne",
    "southwest": "sw",
    "southeast": "se",
    "centre": "center",
}

CARE_MAP = {
    "shortterm rehabilitation nursing": "Skilled Nursing",
    "short term rehabilitation nursing": "Skilled Nursing",
    "short-term rehabilitation nursing": "Skilled Nursing",
    "skilled nursing": "Skilled Nursing",
    "memory support": "Memory Care",
    "memory care": "Memory Care",
    "assisted living": "Assisted Living",
    "independent living": "Independent Living",
}


def collapse(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip())


def normalize_text(value: str) -> str:
    lowered = collapse(value).lower().replace("&", " and ")
    return re.sub(r"\s+", " ", lowered.translate(str.maketrans("", "", string.punctuation))).strip()


def normalize_street(value: str) -> str:
    tokens = normalize_text(value).split()
    return " ".join(STREET_REPLACEMENTS.get(token, token) for token in tokens)


def street_number(value: str) -> str:
    match = re.match(r"\s*(\d+)", value or "")
    return match.group(1) if match else ""


def normalize_phone(value: str) -> str:
    digits = re.sub(r"\D", "", value or "")
    return digits[1:] if len(digits) == 11 and digits.startswith("1") else digits


def normalize_care_type(values: list[str] | str) -> str:
    if isinstance(values, str):
        raw_values = [values]
    else:
        raw_values = values
    normalized = [normalize_text(v).replace(" and ", " ").replace("term", "term") for v in raw_values]
    mapped = [CARE_MAP[v] for v in normalized if v in CARE_MAP]
    if "Skilled Nursing" in mapped:
        return "Skilled Nursing"
    return mapped[0] if mapped else collapse(raw_values[0] if raw_values else "")


def token_set(value: str) -> set[str]:
    stop = {"the", "of", "at", "and", "bellhaven", "health", "healthcare", "care", "center", "centre", "rehab", "rehabilitation", "nursing"}
    return {t for t in normalize_text(value).split() if t not in stop and len(t) > 2}


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, normalize_text(a), normalize_text(b)).ratio()


def street_similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, normalize_street(a), normalize_street(b)).ratio()


def is_po_box(value: str) -> bool:
    return normalize_text(value).startswith("po box")
