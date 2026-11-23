"""Company name matching shared by discovery and enrichment."""

import re

LEGAL_SUFFIX_RE = re.compile(r"\b(limited|ltd|plc|llp|group|holdings|uk)\b")


def normalise_name(name: str) -> str:
    # Lowercase, punctuation and legal suffixes dropped: "Acme Ltd." -> "acme".
    words = re.sub(r"[^a-z0-9 ]", " ", name.lower())
    return " ".join(LEGAL_SUFFIX_RE.sub(" ", words).split())
