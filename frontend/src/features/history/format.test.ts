import { describe, expect, it } from "vitest";

import { describeChanges, describeEntry, type AuditEntry } from "@/features/history/format";

function entry(overrides: Partial<AuditEntry>): AuditEntry {
  return {
    id: "1",
    entity: "vacancy",
    entity_id: "v1",
    action: "correct",
    actor_id: null,
    actor_name: null,
    before: null,
    after: null,
    created_at: "2026-11-06T10:00:00Z",
    ...overrides,
  };
}

describe("describeChanges", () => {
  it("lists moved fields and skips context keys", () => {
    const text = describeChanges(
      { company_id: "c1", title: "Finance Lead", location: "London" },
      { company_id: "c1", title: "CFO", location: null },
    );
    expect(text).toBe("title from Finance Lead to CFO; location from London to none");
  });

  it("describes fields that only exist after", () => {
    expect(describeChanges(null, { own_role: true })).toBe("Our role yes");
  });
});

describe("describeEntry", () => {
  it("names the corrected role", () => {
    const text = describeEntry(
      entry({
        before: { vacancy_title: "Finance Lead", seniority: "senior" },
        after: { vacancy_title: "Finance Lead", seniority: "executive" },
      }),
    );
    expect(text).toBe("Corrected Finance Lead: seniority from senior to executive");
  });

  it("describes company status changes", () => {
    const text = describeEntry(
      entry({
        entity: "project_company",
        action: "update_status",
        before: { project_id: "p", status: "new" },
        after: { project_id: "p", status: "monitoring" },
      }),
    );
    expect(text).toBe("Changed company status from new to monitoring");
  });

  it("falls back to entity and action", () => {
    expect(describeEntry(entry({ entity: "exclusion", action: "create" }))).toBe("exclusion create");
  });
});

describe("template entries", () => {
  const base = { entity: "template", entity_id: "t1" };

  it("describes saving, renaming, replacing and deleting", () => {
    expect(describeEntry(entry({ ...base, action: "create", after: { name: "UK fintech" } }))).toBe(
      "Saved the template UK fintech",
    );
    expect(
      describeEntry(
        entry({ ...base, action: "update", before: { name: "A" }, after: { name: "B" } }),
      ),
    ).toBe("Renamed the template A to B");
    expect(
      describeEntry(
        entry({
          ...base,
          action: "update",
          before: { name: "UK fintech", criteria: {} },
          after: { criteria: { description: "x" } },
        }),
      ),
    ).toBe("Replaced the criteria of the template UK fintech");
    expect(
      describeEntry(entry({ ...base, action: "delete", before: { name: "UK fintech" } })),
    ).toBe("Deleted the template UK fintech");
  });
});
