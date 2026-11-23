from sqlalchemy.dialects import postgresql

from app.features.schedules.queries import company_schedule_select


def compiled() -> str:
    return " ".join(
        str(company_schedule_select().compile(dialect=postgresql.dialect())).split()
    )


def test_host_project_is_one_the_company_is_linked_to() -> None:
    # Regression: a nested EXISTS here did not tie the project to the outer
    # company, so every company got the org's first project by name. The host
    # must come from the company's own project_companies rows.
    sql = compiled()
    host = sql[sql.index("(SELECT projects.id") : sql.index("AS host_project_id")]
    assert (
        "JOIN project_companies ON project_companies.project_id = projects.id" in host
    )
    assert "project_companies.company_id = companies.id" in host
    # companies is the outer row, never a table of its own inside the subquery.
    assert "FROM companies" not in host


def test_last_company_run_matches_runs_naming_the_company() -> None:
    sql = compiled()
    assert "runs.kind = %(kind_1)s" in sql
    assert "jsonb_build_array(CAST(companies.id AS TEXT))" in sql
