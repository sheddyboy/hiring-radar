from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    PrimaryKeyConstraint,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.db import metadata


def timestamp(name: str) -> Column:
    return Column(
        name, DateTime(timezone=True), nullable=False, server_default=func.now()
    )


# One row per real company per org, keyed by canonical (registrable) domain.
companies = Table(
    "companies",
    metadata,
    Column("id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    # No separate org_id index: the unique constraint below leads with org_id.
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False),
    Column("name", Text, nullable=False),
    Column("domain", Text, nullable=False),
    Column("website", Text),
    Column("linkedin_url", Text),
    Column("hq_location", Text),
    Column("sector", Text),
    Column("summary", Text),
    Column("size_band", Text),
    Column("funding_note", Text),
    Column("funding_stage", Text),
    Column("funding_date", Date),
    Column("operating_geographies", ARRAY(Text)),
    Column("companies_house_number", Text),
    Column("careers_url", Text),
    Column("ats_provider", Text),
    Column("ats_board", Text),
    # Who set the board: refresh clears a dead 'detected' or 'probed' board and
    # looks again, but never a consultant's. Null when there is no board.
    Column("ats_origin", Text),
    # Which evidence source_url backs each enriched field: {field: source_url}.
    Column("field_sources", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    # Last enrichment attempt, so empty results are not searched again at once.
    Column("enriched_at", DateTime(timezone=True)),
    # Its own refresh schedule, or 'default' to follow its projects' schedules.
    Column("refresh_frequency", Text, nullable=False, server_default=text("'default'")),
    # When a refresh run last processed it, whatever the outcome.
    Column("last_refreshed_at", DateTime(timezone=True)),
    # When a signals run last checked its news, so projects sharing it search once.
    Column("signals_checked_at", DateTime(timezone=True)),
    # When a refresh last searched the web for its roles (slice 19), so a
    # company refreshed every 2 hours is still searched at most once a day.
    Column("roles_searched_at", DateTime(timezone=True)),
    timestamp("created_at"),
    timestamp("updated_at"),
    UniqueConstraint("org_id", "domain"),
    CheckConstraint(
        "ats_origin IN ('consultant', 'detected', 'probed')", name="ats_origin"
    ),
    CheckConstraint(
        "refresh_frequency IN ('default', 'every_2_hours', 'every_4_hours',"
        " 'every_12_hours', 'daily')",
        name="refresh_frequency",
    ),
)

# Other domains that belong to a company (brands, subsidiaries, redirects).
company_aliases = Table(
    "company_aliases",
    metadata,
    Column(
        "company_id",
        Uuid,
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False),
    Column("alias_domain", Text, nullable=False),
    Column("kind", Text, nullable=False),
    timestamp("created_at"),
    CheckConstraint("kind IN ('brand', 'subsidiary', 'redirect')", name="kind"),
    # An alias domain points at exactly one company in the org.
    PrimaryKeyConstraint("org_id", "alias_domain"),
)

# A company's place in one project: triage status and fit score with reasons.
project_companies = Table(
    "project_companies",
    metadata,
    Column(
        "project_id",
        Uuid,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "company_id",
        Uuid,
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False, index=True),
    Column("status", Text, nullable=False, server_default="new"),
    Column("fit_score", Integer),
    Column("fit_reasons", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("added_by", Text, nullable=False),
    Column("approved_by", Uuid, ForeignKey("profiles.id")),
    # The Exa webset item that found it; null for uploads and manual adds.
    Column("exa_item_id", Text),
    # What a consultant should check before trusting the facts: a list of
    # {code, detail, values, source_urls}, e.g. Exa's checks disagreeing.
    Column("review_flags", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    timestamp("created_at"),
    timestamp("updated_at"),
    PrimaryKeyConstraint("project_id", "company_id"),
    CheckConstraint(
        "status IN ('new', 'researching', 'monitoring', 'priority', 'excluded',"
        " 'archived')",
        name="status",
    ),
    CheckConstraint("fit_score BETWEEN 0 AND 100", name="fit_score"),
    CheckConstraint("added_by IN ('ai', 'user')", name="added_by"),
)

# Short extracts and links backing what we know about a company.
# vacancy_id is set when the evidence is a job advert.
evidence = Table(
    "evidence",
    metadata,
    Column("id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False, index=True),
    Column(
        "company_id",
        Uuid,
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("vacancy_id", Uuid, ForeignKey("vacancies.id", ondelete="CASCADE")),
    Column("source_url", Text, nullable=False),
    Column("source_type", Text, nullable=False),
    Column("extract", Text, nullable=False),
    Column("published_at", DateTime(timezone=True)),
    timestamp("retrieved_at"),
    CheckConstraint(
        "source_type IN ('website', 'news', 'search', 'companies_house', 'ats')",
        name="source_type",
    ),
    # Reruns that see the same page add nothing new.
    UniqueConstraint("company_id", "source_url"),
)
