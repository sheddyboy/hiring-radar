"""ATS feeds for demo companies, in each provider's own format.

The replay serves these to refresh, and the seed reads its ATS roles back
through the real parsers (parse_job), so a replayed refresh finds exactly the
roles the seed stored and records no false changes.

A demo job: {"id", "title", "url", "location", "workplace", "extract", "posted"}.
"""

import json
from datetime import datetime
from email.utils import format_datetime
from html import escape
from typing import Any
from xml.etree import ElementTree as ET

from app.features.vacancies.sources import (
    ashby,
    greenhouse,
    lever,
    teamtailor,
    workable,
)

PROVIDERS = ("greenhouse", "lever", "ashby", "teamtailor", "workable")
TT = teamtailor.TT_NAMESPACE.split('"')[1]


def job_id(provider: str, company_index: int, n: int) -> str:
    # Greenhouse ids are numbers; the others take any string.
    if provider == "greenhouse":
        return str(4_000_000 + company_index * 100 + n)
    return f"demo-{company_index:02d}-{n:02d}"


def iso(when: datetime) -> str:
    return when.isoformat().replace("+00:00", "Z")


def greenhouse_item(j: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": int(j["id"]),
        "title": j["title"],
        "absolute_url": j["url"],
        "location": {"name": j["location"]},
        "first_published": iso(j["posted"]),
        "content": escape(f"<p>{j['extract']}</p>"),
    }


def lever_item(j: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": j["id"],
        "text": j["title"],
        "hostedUrl": j["url"],
        "categories": {"location": j["location"], "commitment": "Full-time"},
        "workplaceType": j["workplace"],
        "createdAt": int(j["posted"].timestamp() * 1000),
        "descriptionPlain": j["extract"],
    }


def ashby_item(j: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": j["id"],
        "title": j["title"],
        "jobUrl": j["url"],
        "location": j["location"],
        "employmentType": "FullTime",
        "workplaceType": j["workplace"],
        "isListed": True,
        "publishedAt": iso(j["posted"]),
        "descriptionPlain": j["extract"],
    }


def workable_item(j: dict[str, Any]) -> dict[str, Any]:
    return {
        "shortcode": j["id"],
        "title": j["title"],
        "url": j["url"],
        "city": j["location"],
        "telecommuting": j["workplace"] == "remote",
        "employment_type": "Full-time",
        "published_on": j["posted"].date().isoformat(),
        "description": f"<p>{escape(j['extract'])}</p>",
    }


REMOTE_STATUS = {"hybrid": "hybrid", "remote": "fully", "onsite": "none"}


def teamtailor_item(j: dict[str, Any]) -> str:
    return (
        f"<item><guid>{escape(j['id'])}</guid><link>{escape(j['url'])}</link>"
        f"<title>{escape(j['title'])}</title>"
        f"<pubDate>{format_datetime(j['posted'])}</pubDate>"
        f"<description>{escape(j['extract'])}</description>"
        f"<remoteStatus>{REMOTE_STATUS[j['workplace']]}</remoteStatus>"
        f"<tt:locations><tt:location><tt:city>{escape(j['location'])}</tt:city>"
        "</tt:location></tt:locations></item>"
    )


def teamtailor_feed(name: str, jobs: list[dict[str, Any]]) -> str:
    items = "".join(teamtailor_item(j) for j in jobs)
    return (
        f'<?xml version="1.0"?><rss version="2.0" {teamtailor.TT_NAMESPACE}>'
        f"<channel><title>{escape(name)}</title>{items}</channel></rss>"
    )


def board_body(provider: str, name: str, jobs: list[dict[str, Any]]) -> str:
    # The response body the provider would send for these jobs.
    if provider == "teamtailor":
        return teamtailor_feed(name, jobs)
    if provider == "greenhouse":
        return json.dumps({"jobs": [greenhouse_item(j) for j in jobs]})
    if provider == "lever":
        return json.dumps([lever_item(j) for j in jobs])
    if provider == "ashby":
        return json.dumps({"jobs": [ashby_item(j) for j in jobs]})
    return json.dumps({"name": name, "jobs": [workable_item(j) for j in jobs]})


def parse_job(provider: str, j: dict[str, Any]) -> dict[str, Any]:
    # The job dict the real parser makes from this job's feed entry.
    if provider == "greenhouse":
        return greenhouse.to_job(greenhouse.GreenhouseJob(**greenhouse_item(j)))
    if provider == "lever":
        return lever.to_job(lever.LeverPosting(**lever_item(j)))
    if provider == "ashby":
        return ashby.to_job(ashby.AshbyJob(**ashby_item(j)))
    if provider == "workable":
        return workable.to_job([workable.WorkableJob(**workable_item(j))])
    feed = f"<rss {teamtailor.TT_NAMESPACE}>{teamtailor_item(j)}</rss>"
    found = teamtailor.to_job(ET.fromstring(feed).find("item"))
    assert found is not None
    return found
