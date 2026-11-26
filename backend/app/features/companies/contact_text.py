"""Contact details out of what we store about a company (25 Nov review,
finding 2).

Company descriptions and evidence extracts come from websites and search, and
sites print things like "For media enquiries contact: j.smith@acme.com". A
company record never holds a person's email or phone number, so any sentence
with one is dropped before it is stored. Names cannot be found reliably and
are left to the sources' own wording.
"""

import re

from app.features.candidates.checks import PHONE
from app.features.opportunities.checks import EMAIL

# A sentence ends at ., ! or ? followed by space; an email's own dots are not.
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def strip_contact_details(text: str) -> str:
    # The text without the sentences that hold an email address or a phone
    # number; unchanged when it has none.
    if not (EMAIL.search(text) or PHONE.search(text)):
        return text
    sentences = SENTENCE_END.split(text)
    kept = [s for s in sentences if not (EMAIL.search(s) or PHONE.search(s))]
    return " ".join(kept).strip()
