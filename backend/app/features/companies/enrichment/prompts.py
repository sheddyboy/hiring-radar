"""Prompts for enrichment: checking news articles and the facts call."""

from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage


def enrich_company(
    name: str, domain: str, sources: list[dict[str, Any]]
) -> list[BaseMessage]:
    # Sources arrive trimmed: own pages longer than search and news snippets.
    blocks = [f"URL: {s['url']}\n{s['text']}" for s in sources]
    return [
        SystemMessage(
            "You record facts about one company for an executive search firm. "
            "Use only the sources given. Rules:\n"
            "- Only facts about this company, not investors, customers or "
            "similarly named companies.\n"
            "- Every fact needs source_url, exactly as given, and quote: words "
            "copied exactly from that source that state the fact.\n"
            "- funding: the most recent funding round, or ownership if that is "
            "all the sources say (Private equity, Public, Bootstrapped, or Acquired "
            "when another company bought it). date as "
            "YYYY-MM-DD or YYYY-MM if known. null if no source states it.\n"
            "- headcount: an employee count the sources state for this company. "
            "null if none.\n"
            "- geographies: countries or cities where the company has offices or "
            "operates. The headquarters counts. Empty if none stated.\n"
            "- sector: what the company does, as a short industry label of two "
            'to four words (e.g. "Payments", "Energy software", "Digital '
            'health"); quote the words that describe its business. null if no '
            "source says what it does.\n"
            "- Never guess. Leave a fact out rather than infer it."
        ),
        HumanMessage(
            f"Company: {name} ({domain})\n\nSources:\n\n" + "\n\n".join(blocks)
        ),
    ]
