"""Seeded opportunities (slice 28): rows for the opportunity tables, built
after the companies so each points at a seeded vacancy or signal.

Later stages (contacts, drafts, replies...) add their seeded rows here.
"""

from datetime import UTC, datetime, time, timedelta
from typing import Any
from uuid import UUID, uuid4

from app.features.demo.drafts import compose
from app.features.outreach.checks import all_flags
from app.features.outreach.facts import build_facts
from app.features.schedules.rules import TZ
from app.features.tasks.schedule import add_working_days, follow_up_dates, uk_date

RECENT_DAYS = 90
RECENT_SIGNALS = 3


def find_vacancy(rows: dict, company_id: UUID, title: str) -> dict:
    return next(
        v
        for v in rows["vacancies"]
        if v["company_id"] == company_id and v["title"] == title
    )


def find_signal(rows: dict, company_id: UUID, kind: str) -> dict:
    return next(
        s
        for s in rows["company_signals"]
        if s["company_id"] == company_id and s["kind"] == kind
    )


def add_candidates(
    rows: dict[str, list[dict[str, Any]]],
    base: dict[str, Any],
    specs: list[dict[str, Any]],
    owner_id: UUID,
    ago,
) -> dict[str, dict]:
    # Fictional anonymised profiles (slice 30), by key.
    by_key = {}
    for n, spec in enumerate(specs):
        created = ago(25 - n)
        row = (
            base
            | {k: v for k, v in spec.items() if k != "key"}
            | {
                "id": uuid4(),
                "status": "active",
                "created_by": owner_id,
                "created_at": created,
                "updated_at": created,
            }
        )
        rows["candidates"].append(row)
        by_key[spec["key"]] = row
    return by_key


def add_pick(rows, base, opportunity: dict, spec: dict, candidates: dict, when) -> None:
    candidate = candidates[spec["key"]]
    rows["opportunity_candidates"].append(
        base
        | {"opportunity_id": opportunity["id"], "candidate_id": candidate["id"]}
        | {"score": spec["score"], "reasons": spec["reasons"], "source": "llm"}
        | {"run_id": None, "created_at": when, "updated_at": when}
    )
    rows["opportunity_events"].append(
        base
        | {"opportunity_id": opportunity["id"], "kind": "candidate_picked"}
        | {"actor_id": None, "created_at": when}
        | {
            "data": {
                "candidate_id": str(candidate["id"]),
                "headline": candidate["headline"],
                "score": spec["score"],
            }
        }
    )


def add_contact(rows, base, opportunity, company, title, owner_id, when) -> dict:
    # A fictional person from the company's `people`, found and linked as Find
    # contact would. Only for a seeded email that has been sent (slice 33),
    # which needs someone it went to; every other contact is found live.
    from app.integrations.contacts.fake import load_people

    key, people = load_people(company["domain"])
    n, person = next((n, p) for n, p in enumerate(people) if p["title"] == title)
    contact = base | {
        "id": uuid4(),
        "company_id": company["id"],
        "full_name": person["name"],
        "job_title": person["title"],
        "email": person["email"],
        "source": "fake",
        "provider_ref": f"fake:{key}:{n}",
        "unsubscribed_at": None,
        "created_by": owner_id,
        "created_at": when,
    }
    rows["contacts"].append(contact)
    opportunity["contact_id"] = contact["id"]
    rows["opportunity_events"].append(
        base
        | {"opportunity_id": opportunity["id"], "kind": "contact_found"}
        | {"actor_id": owner_id, "created_at": when}
        | {
            "data": {
                "contact_id": str(contact["id"]),
                "job_title": contact["job_title"],
                "found": 1,
            }
        }
    )
    return contact


def sent_moment(now: datetime, working_days_ago: int) -> datetime:
    # 10:00 UK time, that many working days before the latest working day
    # (today on a weekday, Friday at a weekend), so a follow-up due that many
    # working days after the send reads "Due today" on a weekday.
    day = uk_date(now)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    day = add_working_days(day, -working_days_ago)
    return datetime.combine(day, time(10), tzinfo=TZ).astimezone(UTC)


def add_sent(rows, base, opportunity, message, contact, owner_id, sent_at) -> None:
    # Approved and sent to the contact (slice 32), which schedules the two
    # follow-ups (slice 33): step 1 is due by the time the demo starts.
    submitted = sent_at - timedelta(minutes=30)
    opportunity["stage"] = "contacted"
    message |= {
        "status": "sent",
        "contact_id": contact["id"],
        "submitted_by": owner_id,
        "submitted_at": submitted,
        "decided_by": owner_id,
        "decided_at": sent_at,
        "sent_at": sent_at,
        "smtp_message_id": f"<seed-{message['id'].hex}@hiringradar.example>",
        "updated_at": sent_at,
    }
    event = base | {"opportunity_id": opportunity["id"]}
    data = {"contact_id": str(contact["id"]), "job_title": contact["job_title"]}
    dates = follow_up_dates(sent_at)
    for kind, when, payload, actor in [
        ("draft_submitted", submitted, {}, owner_id),
        ("draft_approved", sent_at, {}, owner_id),
        ("email_sent", sent_at, data, owner_id),
        ("stage_changed", sent_at, {"before": "open", "after": "contacted"}, None),
        (
            "follow_ups_scheduled",
            sent_at,
            {"due": [d.isoformat() for _, d in dates]},
            None,
        ),
    ]:
        rows["opportunity_events"].append(
            event
            | {"kind": kind, "data": payload, "actor_id": actor, "created_at": when}
        )
    for step, due in dates:
        rows["tasks"].append(
            base
            | {"id": uuid4(), "opportunity_id": opportunity["id"], "kind": "email"}
            | {"step": step, "due_on": due, "status": "open", "note": None}
            | {"stop_reason": None, "stop_detail": None, "stopped_at": None}
            | {"done_at": None, "done_by": None, "created_by": None}
            | {"created_at": sent_at, "updated_at": sent_at}
        )


def add_draft(
    rows,
    base,
    opportunity,
    vacancy,
    company,
    spec,
    candidate,
    sender,
    owner_id,
    when,
    now,
):
    # The opportunity's first email, from the facts the live run would build:
    # the role, the company, its recent news, the hiring manager, the
    # candidate, the contact when one is seeded, and the sender.
    # `status: pending` seeds it as submitted for approval (slice 32), so the
    # Outreach queue is not empty; approving it needs a contact found first.
    # `status: sent` (slice 33) seeds the contact and sends it
    # `sent_working_days_ago`, with its follow-ups scheduled.
    recent = sorted(
        (
            s
            for s in rows["company_signals"]
            if s["company_id"] == company["id"]
            and s["published_at"] >= when - timedelta(days=RECENT_DAYS)
        ),
        key=lambda s: s["published_at"],
        reverse=True,
    )[:RECENT_SIGNALS]
    o = {
        "company_name": company["name"],
        "company_sector": company["sector"],
        "company_size_band": company["size_band"],
        "company_funding_stage": company["funding_stage"],
        "vacancy_title": vacancy["title"],
        "vacancy_location": vacancy["location"],
        "hiring_manager_role": opportunity["hiring_manager_role"],
    }
    contact = None
    if spec.get("contact"):
        found = when - timedelta(minutes=5)
        contact = add_contact(
            rows, base, opportunity, company, spec["contact"], owner_id, found
        )
    facts = build_facts(o, recent, candidate, contact, sender)
    draft = compose(facts, spec)
    rows["outreach_messages"].append(
        base
        | {"id": uuid4(), "opportunity_id": opportunity["id"], "kind": "first_touch"}
        | {"status": "draft", "contact_id": None, "candidate_id": candidate["id"]}
        | {"subject": draft["subject"], "body": draft["body"], "facts": facts}
        | {"flags": all_flags(draft["subject"], draft["body"], facts, draft["claims"])}
        | {"run_id": None, "created_by": None, "edited_by": None, "edited_at": None}
        | {"created_at": when, "updated_at": when}
    )
    message = rows["outreach_messages"][-1]
    pending = spec.get("status") == "pending"
    submitted = when + timedelta(minutes=20)
    message |= {
        "status": "pending" if pending else "draft",
        "submitted_by": owner_id if pending else None,
        "submitted_at": submitted if pending else None,
        "decided_by": None,
        "decided_at": None,
        "decision_comment": None,
        "sent_at": None,
        "smtp_message_id": None,
        "send_error": None,
        "task_id": None,
        "updated_at": submitted if pending else when,
    }
    rows["opportunity_events"].append(
        base
        | {"opportunity_id": opportunity["id"], "kind": "draft_created"}
        | {"actor_id": None, "created_at": when}
        | {
            "data": {
                "flags": len(rows["outreach_messages"][-1]["flags"]),
                "candidate_id": str(candidate["id"]),
            }
        }
    )
    if pending:
        rows["opportunity_events"].append(
            base
            | {"opportunity_id": opportunity["id"], "kind": "draft_submitted"}
            | {"data": {}, "actor_id": owner_id, "created_at": submitted}
        )
    if spec.get("status") == "sent" and contact is not None:
        sent_at = sent_moment(now, spec["sent_working_days_ago"])
        add_sent(rows, base, opportunity, message, contact, owner_id, sent_at)


def add_opportunities(
    rows: dict[str, list[dict[str, Any]]],
    base: dict[str, Any],
    specs: list[dict[str, Any]],
    projects: dict[str, dict],
    companies: dict[str, dict],
    candidates: dict[str, dict],
    sender: dict[str, str],
    owner_id: UUID,
    ago,
    audit,
) -> None:
    for spec in specs:
        company = companies[spec["company"]]
        created: datetime = ago(spec["days"])
        vacancy = signal = None
        if "vacancy" in spec:
            vacancy = find_vacancy(rows, company["id"], spec["vacancy"])
            label = {"vacancy_title": vacancy["title"]}
        else:
            signal = find_signal(rows, company["id"], spec["signal"])
            label = {"signal_summary": signal["summary"]}
        hm = spec["hiring_manager"]
        row = base | {
            "id": uuid4(),
            "project_id": projects[spec["project"]]["id"],
            "company_id": company["id"],
            "vacancy_id": vacancy["id"] if vacancy else None,
            "signal_id": signal["id"] if signal else None,
            "stage": spec["stage"],
            "hiring_manager_role": hm["role"],
            "hiring_manager_reason": hm["reason"],
            "hiring_manager_confidence": hm["confidence"],
            "hiring_manager_alternatives": hm["alternatives"],
            "hiring_manager_source": "llm",
            "contact_id": None,
            "replied_at": None,
            "replied_by": None,
            "created_by": owner_id,
            "created_at": created,
            "updated_at": created + timedelta(minutes=1),
        }
        rows["opportunities"].append(row)
        event = base | {"opportunity_id": row["id"]}
        rows["opportunity_events"].append(
            event
            | {"kind": "created", "data": label, "actor_id": owner_id}
            | {"created_at": created}
        )
        rows["opportunity_events"].append(
            event
            | {"kind": "hiring_manager_set", "actor_id": None}
            | {"data": {"role": hm["role"], "confidence": hm["confidence"]}}
            | {"created_at": created + timedelta(minutes=1)}
        )
        keys = ("project_id", "company_id", "vacancy_id", "signal_id")
        after = {k: str(row[k]) if row[k] else None for k in keys}
        after |= label | {"company_name": company["name"]}
        audit("opportunity", row["id"], "create", created, after=after)
        if "candidate" in spec:
            when = created + timedelta(minutes=5)
            add_pick(rows, base, row, spec["candidate"], candidates, when)
        if "draft" in spec and vacancy is not None:
            candidate = candidates[spec["candidate"]["key"]]
            when = created + timedelta(minutes=15)
            add_draft(
                rows,
                base,
                row,
                vacancy,
                company,
                spec["draft"],
                candidate,
                sender,
                owner_id,
                when,
                ago(0),
            )
