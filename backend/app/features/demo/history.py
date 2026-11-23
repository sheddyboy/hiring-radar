"""Demo run history: runs, their events, Exa costs, and the research note.

Part of build.py's output, kept apart so each file stays small.
"""

from datetime import timedelta
from typing import Any
from uuid import uuid4


def research_sources(notes: dict[str, Any]) -> list[dict[str, str]]:
    # One source per URL the note cites, first field wins, like checks.py.
    seen: dict[str, str] = {}
    for field in ("funding", "recent_developments", "leadership_changes"):
        for item in notes.get(field, []):
            seen.setdefault(item["url"], f"structured.{field}")
    for item in notes.get("hiring_signals", []):
        seen.setdefault(item["url"], "structured.hiring_signals")
    return [{"url": u, "title": None, "field": f} for u, f in seen.items()]


def run_rows(rows, base, runs, projects, companies, research, owner_id, ago) -> None:
    for spec in runs:
        project = projects[spec["project"]]
        started = ago(spec["days"])
        finished = started + timedelta(minutes=spec["minutes"])
        payload: dict[str, Any] = {}
        if spec["kind"] == "discovery":
            payload = {"target": spec["stats"].get("target", 10)}
        if spec.get("company"):
            payload = {"company_id": str(companies[spec["company"]]["id"])}
        run = base | {
            "id": uuid4(),
            "project_id": project["id"],
            "created_by": owner_id,
            "kind": spec["kind"],
            "status": spec["status"],
            "payload": payload,
            "stats": spec["stats"],
            "error": spec.get("error"),
            "created_at": started - timedelta(seconds=5),
            "started_at": started,
            "finished_at": finished,
        }
        rows["runs"].append(run)
        rows["audit_log"].append(
            base
            | {"actor_id": owner_id, "entity": "run", "entity_id": run["id"]}
            | {"action": "create", "before": None}
            | {"after": {"kind": spec["kind"], "project_id": str(project["id"])}}
            | {"created_at": run["created_at"]}
        )
        add_events(rows, base, run, spec, started, finished)
        if spec.get("exa"):
            exa = spec["exa"]
            rows["exa_calls"].append(
                base
                | {"id": uuid4(), "project_id": project["id"], "run_id": run["id"]}
                | {"kind": exa["kind"], "exa_id": None, "status": "completed"}
                | {"cost_dollars": exa["cost"], "cost_source": exa["source"]}
                | {"units": exa["units"], "dashboard_url": None}
                | {"created_at": started, "finished_at": finished}
            )
        if spec["kind"] == "research":
            add_research(rows, base, run, project, companies, research, finished)


def add_events(rows, base, run, spec, started, finished) -> None:
    event = base | {"run_id": run["id"], "data": {}}
    messages = [("started", f"Started {spec['kind']} run")]
    messages += [("progress", m) for m in spec["events"]]
    end = {"done": "Run finished", "failed": "Run failed", "cancelled": "Run cancelled"}
    messages.append((spec["status"], end[spec["status"]]))
    step = (finished - started) / max(len(messages) - 1, 1)
    for i, (kind, message) in enumerate(messages):
        rows["run_events"].append(
            event | {"kind": kind, "message": message, "created_at": started + step * i}
        )


def add_research(rows, base, run, project, companies, research, finished) -> None:
    notes = research["notes"]
    rows["company_research"].append(
        base
        | {"id": uuid4(), "company_id": companies[research["company"]]["id"]}
        | {"project_id": project["id"], "run_id": run["id"]}
        | {"effort": research["effort"], "summary": notes["overview"]}
        | {"notes": notes, "sources": research_sources(notes)}
        | {"cost_dollars": 0.1, "cost_source": "exa", "created_at": finished}
    )
