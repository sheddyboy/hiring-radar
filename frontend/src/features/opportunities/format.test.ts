import { describe, expect, it } from "vitest";

import {
  alternativesLabel,
  awaitingRole,
  describeEvent,
  pursuedLabel,
  title,
} from "@/features/opportunities/format";

const blank = { stage: "open" as const, hiring_manager_role: null, hiring_manager_source: null };

describe("awaitingRole", () => {
  it("waits only for an open opportunity nobody has answered", () => {
    expect(awaitingRole(blank)).toBe(true);
    expect(
      awaitingRole({ ...blank, hiring_manager_role: "CEO", hiring_manager_source: "llm" }),
    ).toBe(false);
    expect(awaitingRole({ ...blank, stage: "lost" })).toBe(false);
  });
});

describe("pursuedLabel and title", () => {
  it("names the role, or the news for a signal lead", () => {
    const role = {
      vacancy_title: "Chief Financial Officer",
      signal_kind: null,
      signal_summary: null,
    };
    expect(pursuedLabel(role)).toBe("Chief Financial Officer");
    const news = {
      vacancy_title: null,
      signal_kind: "expansion",
      signal_summary: "Opened a Berlin office.",
    };
    expect(pursuedLabel(news)).toBe("Expansion: Opened a Berlin office.");
    expect(title({ vacancy_title: "CFO", company_name: "Northwind Pay" })).toBe(
      "CFO at Northwind Pay",
    );
    expect(title({ vacancy_title: null, company_name: "Tallyhawk" })).toBe("Tallyhawk: news lead");
  });
});

describe("describeEvent", () => {
  it("reads each kind as a sentence", () => {
    expect(describeEvent({ kind: "created", data: { vacancy_title: "CFO" } })).toBe(
      "Pursued the role CFO",
    );
    expect(
      describeEvent({ kind: "created", data: { signal_summary: "Opened a Berlin office." } }),
    ).toBe("Pursued the news: Opened a Berlin office.");
    expect(
      describeEvent({ kind: "hiring_manager_set", data: { role: "CEO", confidence: "high" } }),
    ).toBe("Likely hiring manager: CEO (high confidence)");
    expect(
      describeEvent({
        kind: "hiring_manager_corrected",
        data: { before: "CEO", after: "Founder and CEO" },
      }),
    ).toBe("Hiring manager corrected from CEO to Founder and CEO");
    expect(describeEvent({ kind: "stage_changed", data: { before: "open", after: "won" } })).toBe(
      "Stage moved from Open to Won",
    );
    expect(describeEvent({ kind: "reply_received", data: {} })).toBe("reply received");
  });
});

describe("contact events", () => {
  it("name the role, never the person", () => {
    expect(describeEvent({ kind: "contact_found", data: { found: 2, job_title: "CEO" } })).toBe(
      "Found 2 people; best match: CEO",
    );
    expect(describeEvent({ kind: "contact_not_found", data: { roles: ["CTO", "CEO"] } })).toBe(
      "Nobody found holding CTO or CEO",
    );
    expect(describeEvent({ kind: "contact_chosen", data: { job_title: "Chair" } })).toBe(
      "Contact set to the Chair",
    );
    expect(describeEvent({ kind: "contact_removed", data: { job_title: "CEO" } })).toBe(
      "Contact removed (CEO)",
    );
  });
});

describe("candidate events", () => {
  it("name the profile headline", () => {
    expect(
      describeEvent({ kind: "candidate_picked", data: { headline: "CFO for lenders", score: 88 } }),
    ).toBe("Lead with: CFO for lenders (88 fit)");
    expect(describeEvent({ kind: "candidate_chosen", data: { headline: "CFO for lenders" } })).toBe(
      "Candidate chosen: CFO for lenders",
    );
  });
});

describe("draft events", () => {
  it("count what is left to check", () => {
    expect(describeEvent({ kind: "draft_created", data: { flags: 0 } })).toBe("Email drafted");
    expect(describeEvent({ kind: "draft_edited", data: { flags: 2 } })).toBe(
      "Draft edited, 2 to check",
    );
  });
});

describe("approval events", () => {
  it("read as steps", () => {
    expect(describeEvent({ kind: "draft_submitted", data: {} })).toBe("Submitted for approval");
    expect(describeEvent({ kind: "email_sent", data: { job_title: "CEO" } })).toBe(
      "Email sent to the CEO",
    );
    expect(
      describeEvent({ kind: "send_failed", data: { error: "The mail server did not take it" } }),
    ).toBe("Send failed: The mail server did not take it");
  });
});

describe("describeEvent for follow-ups", () => {
  const line = (kind: string, data: Record<string, unknown> = {}) => describeEvent({ kind, data });
  it("describes the sequence without naming anyone", () => {
    expect(line("follow_ups_scheduled", { due: ["2026-11-24", "2026-11-30"] })).toBe(
      "Follow-ups scheduled for 24 Nov and 30 Nov",
    );
    expect(line("draft_created", { flags: 0, step: 1 })).toBe("Follow-up 1 drafted");
    expect(line("email_sent", { job_title: "CEO", follow_up: true })).toBe(
      "Follow-up sent to the CEO",
    );
    expect(line("follow_ups_stopped", { reason: "replied", detail: "They replied" })).toBe(
      "Follow-ups stopped: They replied",
    );
    expect(line("follow_ups_finished")).toBe("Follow-ups finished with no reply");
    expect(line("reply_marked")).toBe("Marked as replied");
    expect(line("unsubscribed", { job_title: "CEO" })).toBe("The CEO unsubscribed");
    expect(line("task_skipped", { kind: "email", step: 2 })).toBe("Follow-up 2 skipped");
    expect(line("call_task_added", { due_on: "2026-12-01" })).toBe("Call task added for 1 Dec");
  });
});


describe("describeEvent for replies", () => {
  const line = (kind: string, data: Record<string, unknown> = {}) => describeEvent({ kind, data });
  it("says what the reply did without its text", () => {
    expect(line("reply_added")).toBe("Reply pasted");
    expect(line("reply_classified", { class: "meeting" })).toBe("Reply read as meeting");
    expect(line("reply_overridden", { before: "interested", after: "out_of_office" })).toBe(
      "Reply changed from interested to out of office",
    );
    expect(line("follow_ups_paused", { until: "2026-12-01" })).toBe(
      "Follow-ups paused until 1 Dec",
    );
    expect(
      line("stage_changed", { before: "contacted", after: "meeting", reply_class: "meeting" }),
    ).toBe("Stage moved from Contacted to Meeting (reply: meeting)");
  });
});

describe("alternativesLabel", () => {
  it("says the AI suggested them once a consultant set the role", () => {
    const alts = { hiring_manager_alternatives: ["Co-founder", "Chair"] };
    expect(alternativesLabel({ ...alts, hiring_manager_source: "llm" })).toBe(
      "Could also be: Co-founder, Chair",
    );
    expect(alternativesLabel({ ...alts, hiring_manager_source: "consultant" })).toBe(
      "The AI also suggested: Co-founder, Chair (Find contact looks for these too)",
    );
  });
});
