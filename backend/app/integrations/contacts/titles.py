"""Does a person's job title hold a given role? Shared by every provider.

Titles are compared as words after lower-casing and dropping punctuation and
filler words, with common executive short forms treated as one word, so
"CEO", "Chief Executive Officer" and "Co-founder & CEO" all hold "CEO".
"""

import re

# Long forms first within each entry; each becomes its short form.
SHORT_FORMS: dict[str, tuple[str, ...]] = {
    "ceo": ("chief executive officer", "chief executive"),
    "cfo": ("chief financial officer", "chief finance officer"),
    "coo": ("chief operating officer", "chief operations officer"),
    "cto": ("chief technology officer", "chief technical officer"),
    "cro": ("chief revenue officer",),
    "cpo": ("chief product officer",),
    "chair": ("chair of the board", "chairperson", "chairwoman", "chairman"),
}
FILLER = {"of", "the", "and", "a", "an"}
NON_WORD = re.compile(r"[^a-z0-9]+")


def words(title: str) -> set[str]:
    text = " " + NON_WORD.sub(" ", title.lower().replace("&", " and ")) + " "
    for short, longs in SHORT_FORMS.items():
        for long in longs:
            text = text.replace(f" {long} ", f" {short} ")
    return {w for w in text.split() if w not in FILLER}


def holds_role(title: str, role: str) -> bool:
    # A role naming an executive short form needs that form in the title
    # ("Founder and CEO" is held by "Co-founder & Chief Executive Officer");
    # any other role needs all its words ("Head of Finance" is held by
    # "Head of Finance and Operations").
    wanted = words(role)
    have = words(title)
    key = wanted & SHORT_FORMS.keys()
    if key:
        return key <= have
    return bool(wanted) and wanted <= have
