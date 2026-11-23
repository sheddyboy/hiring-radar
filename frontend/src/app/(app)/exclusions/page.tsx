"use client";

import { useState } from "react";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { AddExclusionForm } from "@/features/exclusions/add-exclusion-form";
import {
  CATEGORY_LABELS,
  KIND_LABELS,
  useExclusions,
  type ExclusionCategory,
  type ExclusionKind,
} from "@/features/exclusions/api";
import { BulkDialog } from "@/features/exclusions/bulk-dialog";
import { ExclusionsTable } from "@/features/exclusions/exclusions-table";
import { KindSelect } from "@/features/exclusions/kind-select";
import { useMe } from "@/lib/auth";

const FILTERS = { all: "All kinds", ...KIND_LABELS };
const CATEGORY_FILTERS = { all: "All categories", ...CATEGORY_LABELS };

export default function ExclusionsPage() {
  const me = useMe(true);
  const [filter, setFilter] = useState<keyof typeof FILTERS>("all");
  const [categoryFilter, setCategoryFilter] = useState<keyof typeof CATEGORY_FILTERS>("all");
  const exclusions = useExclusions(
    filter === "all" ? null : (filter as ExclusionKind),
    categoryFilter === "all" ? null : (categoryFilter as ExclusionCategory),
  );
  const count = exclusions.data?.length ?? 0;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold">Exclusions</h1>
        <p className="text-sm text-muted-foreground">
          Companies discovery must skip: existing clients, live assignments, do-not-contact and
          restricted accounts. Applies to every project in{" "}
          {me.data?.org_name ?? "your organisation"}. A domain also covers its subdomains.
        </p>
      </div>
      <Card>
        <CardHeader>
          <CardTitle>Add an exclusion</CardTitle>
        </CardHeader>
        <CardContent>
          <AddExclusionForm />
        </CardContent>
      </Card>
      <div className="flex items-center gap-3">
        <KindSelect label="Filter by kind" items={FILTERS} value={filter} onChange={setFilter} />
        <KindSelect
          label="Filter by category"
          items={CATEGORY_FILTERS}
          value={categoryFilter}
          onChange={setCategoryFilter}
        />
        {exclusions.data && (
          <span className="text-sm text-muted-foreground">
            {count} {count === 1 ? "exclusion" : "exclusions"}
          </span>
        )}
        <div className="ml-auto">
          <BulkDialog />
        </div>
      </div>
      {exclusions.isPending && <p className="text-muted-foreground">Loading exclusions…</p>}
      {exclusions.error && <p className="text-destructive">{exclusions.error.message}</p>}
      {exclusions.data?.length === 0 && <p className="text-muted-foreground">No exclusions yet.</p>}
      {count > 0 && (
        <ExclusionsTable exclusions={exclusions.data!} canDelete={me.data?.role === "admin"} />
      )}
    </div>
  );
}
