"""Text rules for anonymised candidate profiles and match reasons.

A profile describes a candidate's career, never how to reach or name them:
no email address, link or phone number anywhere in its text. Names and
employer names cannot be detected reliably; the form asks for none.
"""

import re

from app.features.opportunities.checks import has_contact

# Nine or more digits, allowing spaces, dots, dashes and brackets between
# them, with an optional leading +: phone-shaped (UK numbers have 10 or 11),
# but not a year range like "2019-2023" (8) or "£40m".
PHONE = re.compile(r"\+?\d(?:[\s().-]*\d){8,}")

MAX_HEADLINE = 160
MAX_TITLE = 80
MAX_SUMMARY = 600
MAX_ITEM = 200
MAX_ACHIEVEMENTS = 5
MAX_TAGS = 10
MAX_TAG = 60


def has_contact_details(text: str) -> bool:
    return has_contact(text) or bool(PHONE.search(text))


def clean(text: str) -> str:
    return " ".join(text.split())
