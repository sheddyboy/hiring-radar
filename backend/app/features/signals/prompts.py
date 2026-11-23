"""Prompt for reading hiring signals out of news articles about one company."""

from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

# Article text is cut to this before it reaches the LLM.
MAX_SNIPPET = 800


def format_known(known: list[dict[str, Any]]) -> str:
    if not known:
        return "None yet."
    return "\n".join(
        f"- {s['kind']} ({s['published_at']:%Y-%m-%d}): {s['summary']}" for s in known
    )


def extract_signals(
    name: str,
    domain: str,
    articles: list[dict[str, Any]],
    known: list[dict[str, Any]],
) -> list[BaseMessage]:
    blocks = [
        f"URL: {a['url']}\nPublished: {a['published_at']}\n{a['text']}"
        for a in articles
    ]
    return [
        SystemMessage(
            "You read news for a UK executive search firm and "
            "record events at one company that suggest it may hire senior people "
            "soon. Use only the articles given. Kinds:\n"
            "- funding: a funding round, grant or debt raise.\n"
            "- expansion: a new office, country, market or site.\n"
            "- leadership_hire: a new executive or board appointment, or a "
            "senior leader leaving.\n"
            "- acquisition: it bought, merged with or was bought by another "
            "company.\n"
            "- product_launch: a major new product or line of business.\n"
            "- headcount_growth: plans to hire or a stated rise in staff.\n"
            "- restructuring: layoffs, a reorganisation or a turnaround.\n"
            "- other: another event a search firm would care about.\n"
            "Rules:\n"
            "- Only events at this company, not its investors, customers or "
            "similarly named companies.\n"
            "- summary: one short sentence saying what happened. Never name a "
            "person: describe them by role only (a new CFO, the founder).\n"
            "- source_url exactly as given, and quote: words copied exactly from "
            "that article that state the event.\n"
            "- One signal per event. Several articles about the same event, or an "
            "event already in the known list, give no new signal.\n"
            "- Skip routine news: awards, partnerships, opinion pieces, "
            "marketing.\n"
            "- Return an empty list when nothing qualifies. Never guess."
        ),
        HumanMessage(
            f"Company: {name} ({domain})\n\n"
            f"Already known:\n{format_known(known)}\n\n"
            "Articles:\n\n" + "\n\n".join(blocks)
        ),
    ]


def match_articles(
    name: str, domain: str, home_extract: str, articles: list[dict[str, str]]
) -> list[BaseMessage]:
    # Articles that name the company but not its website: are they about it?
    blocks = [f"URL: {a['url']}\n{a['text'][:MAX_SNIPPET]}" for a in articles]
    return [
        SystemMessage(
            "You check news articles for an executive search firm. For each "
            "article, decide whether it is about the company whose website is "
            "described, judged by what the business does and where it is. A "
            "company with a similar name in another line of business is not the "
            "same company. If the article does not say enough to tell, it is not "
            "the same company. Give every article URL exactly as given, and a "
            "reason of one short sentence that names no person."
        ),
        HumanMessage(
            f"Company: {name} ({domain})\nIts website says: {home_extract}\n\n"
            "Articles:\n\n" + "\n\n".join(blocks)
        ),
    ]
