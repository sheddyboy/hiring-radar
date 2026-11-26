from fastapi import APIRouter

from app.features.accounts import routes as accounts
from app.features.activity import routes as activity
from app.features.candidates import picks as candidate_picks
from app.features.candidates import routes as candidates
from app.features.companies import aliases as company_aliases
from app.features.companies import imports as company_imports
from app.features.companies import routes as companies
from app.features.companies.discovery import preview as discovery_preview
from app.features.contacts import routes as contacts
from app.features.exclusions import routes as exclusions
from app.features.health import routes as health
from app.features.history import routes as history
from app.features.opportunities import routes as opportunities
from app.features.outreach import approval as outreach_approval
from app.features.outreach import routes as outreach
from app.features.projects import routes as projects
from app.features.replies import routes as replies
from app.features.research import routes as research
from app.features.runs import routes as runs
from app.features.schedules import routes as schedules
from app.features.signals import routes as signals
from app.features.spend import routes as spend
from app.features.tasks import routes as tasks
from app.features.templates import routes as templates
from app.features.vacancies import corrections as vacancy_corrections
from app.features.vacancies import manual as vacancy_manual
from app.features.vacancies import routes as vacancies

# Single list of feature routers. New feature = one line here.
ROUTERS: list[APIRouter] = [
    health.router,
    accounts.router,
    projects.router,
    exclusions.router,
    runs.router,
    companies.router,
    company_imports.router,
    company_aliases.router,
    discovery_preview.router,
    vacancies.router,
    vacancy_corrections.router,
    vacancy_manual.router,
    history.router,
    templates.router,
    activity.router,
    schedules.router,
    signals.router,
    spend.router,
    research.router,
    opportunities.router,
    contacts.router,
    candidates.router,
    candidate_picks.router,
    outreach.router,
    outreach_approval.router,
    tasks.router,
    replies.router,
]
