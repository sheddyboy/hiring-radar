"""LLM replies in demo replay mode, built from data.json's replay section.

call_llm() answers from here when DEMO_MODE=replay. Replies are matched on what
the prompt names (a role title, a company domain, an article URL), not on its
exact wording, so prompt edits do not break the demo. A node with no replay
gets None, which every caller already treats as a skipped step.
"""

import logging
import re
from typing import Any

from langchain_core.messages import BaseMessage
from pydantic import BaseModel

from app.features.demo import replay_discovery
from app.features.demo.build import dimensions
from app.features.demo.drafts import compose
from app.features.demo.replay_http import (
    company_by,
    data,
    news_results,
    refresh_change,
)

logger = logging.getLogger(__name__)

USAGE = {"llm_calls": 1, "input_tokens": 0, "output_tokens": 0}
ROLE_LINE = re.compile(r"^\[(R\d+)\] (.+) at (.+)$", re.MULTILINE)


def prompt_text(messages: list[BaseMessage]) -> str:
    return "\n".join(str(m.content) for m in messages)


def known_role(title: str, company_name: str) -> tuple[dict, dict] | None:
    # A replay new role, else a seeded one, at the named company.
    for c in data()["companies"]:
        if c["name"] != company_name:
            continue
        for v in refresh_change(c).get("new", []) + c["vacancies"]:
            if v["title"] == title:
                return c, v
    return None


def score_relevance(text: str) -> dict[str, Any]:
    scores = []
    for key, title, company_name in ROLE_LINE.findall(text):
        found = known_role(title.strip(), company_name.strip())
        if found is None:
            continue
        c, v = found
        s = next(iter(v["scores"].values()))
        dims = {d["dimension"]: d for d in dimensions(s["score"], v, c)}
        scores.append(
            {"role": key, "score": s["score"], "reasons": [s["why"]]}
            | {
                name: {"score": d["score"], "reason": d["reason"]}
                for name, d in dims.items()
            }
        )
    return {"scores": scores}


def extract_signals(text: str) -> dict[str, Any]:
    signals = []
    for item in data()["replay"]["news"]:
        c = next(c for c in data()["companies"] if c["key"] == item["company"])
        for result in news_results({"query": c["domain"]}):
            if result["url"] in text and result["title"] == item["title"]:
                signals.append(
                    {
                        "kind": item["kind"],
                        "summary": item["title"] + ".",
                        "source_url": result["url"],
                        "quote": item["text"],
                    }
                )
    return {"signals": signals}


def match_articles(text: str) -> dict[str, Any]:
    urls = re.findall(r"^URL: (\S+)", text, re.MULTILINE)
    reason = "Replayed article about this company"
    return {
        "articles": [{"url": u, "same_company": True, "reason": reason} for u in urls]
    }


COMPANY_LINE = re.compile(r"^Company: .+ \((\S+)\)$", re.MULTILINE)
VACANCY_LINE = re.compile(r"^Vacancy: (.+)$", re.MULTILINE)
SIGNAL_LINE = re.compile(r"^Signal: (\w+): ", re.MULTILINE)


def hiring_manager(text: str) -> dict[str, Any]:
    # Matched on the company's domain and the vacancy title or signal kind in
    # the prompt; anything else gets the fallback, so a replayed run always
    # fills the role.
    domain = COMPANY_LINE.search(text)
    title = VACANCY_LINE.search(text)
    kind = SIGNAL_LINE.search(text)
    c = company_by("domain", domain.group(1)) if domain else None
    for item in data()["replay"]["hiring_manager"]:
        if c is None or item["company"] != c["key"]:
            continue
        if (title and item.get("title") == title.group(1).strip()) or (
            kind and item.get("signal") == kind.group(1)
        ):
            return {
                k: item[k] for k in ("role", "reason", "confidence", "alternatives")
            }
    return data()["replay"]["hiring_manager_fallback"]


CANDIDATE_LINE = re.compile(r"^\[(C\d+)\] (.+?) \| ", re.MULTILINE)
FALLBACK_REASON = (
    "Demo replay: the closest profile to this role by sector and seniority. "
    "With DEMO_LIVE_LLM on, OpenAI picks and explains instead."
)


def candidate_match(text: str) -> dict[str, Any]:
    # The recorded pick for this company and role when its candidate is on
    # the shortlist, else the rules' first choice (C1).
    shown = {headline: key for key, headline in CANDIDATE_LINE.findall(text)}
    domain = COMPANY_LINE.search(text)
    title = VACANCY_LINE.search(text)
    c = company_by("domain", domain.group(1)) if domain else None
    for item in data()["replay"].get("candidate_match", []):
        match = c is not None and item["company"] == c["key"]
        if match and title and item["title"] == title.group(1).strip():
            headline = next(
                (
                    x["headline"]
                    for x in data()["candidates"]
                    if x["key"] == item["candidate"]
                ),
                None,
            )
            if headline in shown:
                return {
                    "candidate": shown[headline],
                    "score": item["score"],
                    "reasons": item["reasons"],
                    "runner_up": "",
                }
    return {
        "candidate": "C1",
        "score": 70,
        "reasons": [FALLBACK_REASON],
        "runner_up": "",
    }


FACT_LINE = re.compile(r"^\[(F\d+)\] (.+)$", re.MULTILINE)


def fact_after(facts: list[tuple[str, str]], prefix: str) -> tuple[str, str] | None:
    # (id, text after the prefix) of the first fact starting with it.
    for fid, text in facts:
        if text.startswith(prefix):
            return fid, text[len(prefix) :]
    return None


def outreach_draft(text: str) -> dict[str, Any]:
    # The recorded draft for this company and role, else a short email built
    # from the facts in the prompt, citing them, so it passes the checks.
    domain = COMPANY_LINE.search(text)
    title = VACANCY_LINE.search(text)
    c = company_by("domain", domain.group(1)) if domain else None
    facts = FACT_LINE.findall(text)
    for item in data()["replay"].get("outreach_draft", []):
        if c is not None and item["company"] == c["key"] and title:
            if item["title"] == title.group(1).strip():
                listed = [{"id": fid, "text": t} for fid, t in facts]
                return compose(listed, item)
    to = fact_after(facts, "Addressed to: ")
    role = fact_after(facts, "The role: ") or fact_after(facts, "News ")
    candidate = fact_after(facts, "Candidate: ")
    achievement = fact_after(facts, "Candidate achievement: ")
    sender = fact_after(facts, "From: ")
    company = c["name"] if c else "your team"
    lines = [f"Hello {to[1].split(',')[0]}," if to else "Hello,", ""]
    claims = []
    if candidate:
        lines.append(
            f"I am working with a candidate who may interest you: {candidate[1]}."
        )
        claims.append({"text": candidate[1], "facts": [candidate[0]]})
    if achievement:
        lines.append(f"Among other things, they: {achievement[1]}.")
        claims.append({"text": achievement[1], "facts": [achievement[0]]})
    if role:
        lines += ["", f"It made me think of {company}: {role[1]}"]
        claims.append({"text": role[1], "facts": [role[0]]})
    lines += ["", "Would a short call this week be useful?", ""]
    lines.append(sender[1] if sender else "")
    subject = f"A candidate for {company}"
    return {"subject": subject, "body": "\n".join(lines).strip(), "claims": claims}


STEP_LINE = re.compile(r"^Follow-up: (\d)$", re.MULTILINE)


def follow_up_draft(text: str) -> dict[str, Any]:
    # The recorded follow-up for this company, role and step, else a short
    # nudge built from the facts in the prompt, citing them. The run sets the
    # subject ("Re: ..."), so the subject here does not matter.
    domain = COMPANY_LINE.search(text)
    title = VACANCY_LINE.search(text)
    step = STEP_LINE.search(text)
    c = company_by("domain", domain.group(1)) if domain else None
    facts = FACT_LINE.findall(text)
    for item in data()["replay"].get("follow_up_draft", []):
        if c is not None and item["company"] == c["key"] and title and step:
            if (item["title"], item["step"]) == (
                title.group(1).strip(),
                int(step.group(1)),
            ):
                listed = [{"id": fid, "text": t} for fid, t in facts]
                return compose(listed, item)
    to = fact_after(facts, "Addressed to: ")
    achievements = [f for f in facts if f[1].startswith("Candidate achievement: ")]
    sender = fact_after(facts, "From: ")
    lines = [f"Hello {to[1].split(',')[0]}," if to else "Hello,", ""]
    lines.append("A short follow-up to my earlier email.")
    claims = []
    if achievements:
        fid, fact = achievements[-1]
        point = fact.removeprefix("Candidate achievement: ")
        lines.append(
            f"One more thing about the candidate: they {point[0].lower()}{point[1:]}."
        )
        claims.append({"text": point, "facts": [fid]})
    lines += ["", "If it is useful, I would be glad to talk.", ""]
    lines.append(sender[1] if sender else "")
    return {"subject": "Follow-up", "body": "\n".join(lines).strip(), "claims": claims}


RECEIVED_LINE = re.compile(r"^Received on: (\d{4}-\d{2}-\d{2})$", re.MULTILINE)
# Words that settle a class when no recording matches, checked in order.
REPLY_KEYWORDS = (
    ("unsubscribe", ("unsubscribe", "remove me", "stop emailing")),
    (
        "out_of_office",
        ("out of office", "out of the office", "on leave", "annual leave"),
    ),
    ("meeting", ("call on", "speak on", "meet", "a call", "diary")),
    ("referral", ("speak to our", "reach out to", "sits with", "contact our")),
    ("not_interested", ("not interested", "no thanks", "not looking")),
    ("not_now", ("not now", "next year", "later", "on hold", "timing")),
)


def reply_classify(text: str) -> dict[str, Any]:
    # The recorded class for a demo example (matched on a phrase), else one
    # from keywords, with medium confidence so the screen says "Check this".
    from datetime import date

    from app.features.demo.examples import return_date

    body = text.split("\nReply:\n", 1)[-1]
    received = RECEIVED_LINE.search(text)
    day = date.fromisoformat(received.group(1)) if received else date.today()
    for item in data()["replay"].get("reply_classify", []):
        if item["match"].lower() in body.lower():
            answer = {
                k: v
                for k, v in item.items()
                if k not in ("match", "return_working_days")
            }
            if "return_working_days" in item:
                answer["return_on"] = return_date(day).isoformat()
            return answer
    lowered = body.lower()
    cls = next(
        (c for c, words in REPLY_KEYWORDS if any(w in lowered for w in words)),
        "interested",
    )
    return {
        "reply_class": cls,
        "confidence": "medium",
        "reason": "Read from the wording of the reply.",
        "next_step": "Check the reply and change the class if it is wrong.",
    }


REPLIES = {
    "score_relevance": score_relevance,
    "extract_signals": extract_signals,
    "match_articles": match_articles,
    "hiring_manager": hiring_manager,
    "candidate_match": candidate_match,
    "outreach_draft": outreach_draft,
    "follow_up_draft": follow_up_draft,
    "reply_classify": reply_classify,
    "discovery_plan": replay_discovery.discovery_plan,
    "score_fit": replay_discovery.score_fit,
    "enrich_company": replay_discovery.enrich_company,
}


def reply[T: BaseModel](
    node: str, schema: type[T], messages: list[BaseMessage]
) -> tuple[T | None, dict[str, int]]:
    build = REPLIES.get(node)
    if build is None:
        logger.warning("demo replay miss: LLM node %s", node)
        return None, USAGE
    return schema.model_validate(build(prompt_text(messages))), USAGE
