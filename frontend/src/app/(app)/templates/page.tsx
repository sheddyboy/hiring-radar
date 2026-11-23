"use client";

import { useTemplates } from "@/features/templates/api";
import { TemplatesTable } from "@/features/templates/templates-table";
import { useMe } from "@/lib/auth";

export default function TemplatesPage() {
  const me = useMe(true);
  const templates = useTemplates();

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold">Targeting templates</h1>
        <p className="text-sm text-muted-foreground">
          Saved project criteria anyone in {me.data?.org_name ?? "your organisation"} can start a
          new project from. Save one with &quot;Save as template&quot; on a project; saving again
          under the same name replaces its criteria.
        </p>
      </div>
      {templates.isPending && <p className="text-muted-foreground">Loading templates…</p>}
      {templates.error && <p className="text-destructive">{templates.error.message}</p>}
      {templates.data?.length === 0 && <p className="text-muted-foreground">No templates yet.</p>}
      {templates.data && templates.data.length > 0 && (
        <TemplatesTable templates={templates.data} me={me.data} />
      )}
    </div>
  );
}
