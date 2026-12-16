"""Address matching helpers for the anonymous public catalog probe."""
from __future__ import annotations

import re
import unicodedata


def normalize_address_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold().replace("ё", "е")
    return re.sub(r"\s+", " ", value).strip()


def matches_strogino_7k1(value: str) -> bool:
    normalized = normalize_address_text(value)
    has_street = "строгин" in normalized
    has_house = bool(re.search(r"(?<!\d)7\s*к\s*1(?!\d)", normalized))
    return has_street and has_house
