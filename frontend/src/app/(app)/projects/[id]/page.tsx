"use client";

import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useProjectCompanies } from "@/features/companies/api";
import { CompaniesTab, type CompanyFilter } from "@/features/companies/companies-tab";
import { HistoryList } from "@/features/history/history-list";
import {
  STATUS_LABELS,
  useCloneProject,
  useProject,
  useUpdateProject,
} from "@/features/projects/api";
import { CriteriaView } from "@/features/projects/criteria-view";
import { ProjectForm } from "@/features/projects/project-form";
import { RunsTab } from "@/features/runs/runs-tab";
import { useOrgSchedule } from "@/features/settings/api";
import { scheduleText } from "@/features/settings/format";
import { SignalsTab } from "@/features/signals/signals-tab";
import { SaveTemplateDialog } from "@/features/templates/save-template-dialog";
import { VacanciesTab } from "@/features/vacancies/vacancies-tab";

export default function ProjectPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const project = useProject(id);
  const org = useOrgSchedule();
  const update = useUpdateProject(id);
  const clone = useCloneProject(id);
  const [editing, setEditing] = useState(false);
  // ?tab= and ?run= let other pages (Activity) open a project on a given run.
  const params = useSearchParams();
  const [tab, setTab] = useState(params.get("tab") ?? "overview");
  const [companyFilter, setCompanyFilter] = useState<CompanyFilter>("all");
  const [reviewClicks, setReviewClicks] = useState(0);
  // Companies discovery proposed (scheduled or manual) that nobody has triaged yet.
  const proposed = useProjectCompanies(id, "new");

  if (project.isPending) return <p className="text-muted-foreground">Loading project…</p>;
  if (project.error) return <p className="text-destructive">{project.error.message}</p>;
  const p = project.data;

  function cloneProject() {
    clone.mutate(undefined, {
      onSuccess: (copy) => {
        toast.success("Project cloned");
        router.push(`/projects/${copy.id}`);
      },
      onError: (error) => toast.error(error.message),
    });
  }

  if (editing) {
    return (
      <div className="flex max-w-3xl flex-col gap-6">
        <h1 className="text-2xl font-semibold">Edit {p.name}</h1>
        <ProjectForm
          initial={p}
          submitLabel="Save changes"
          busy={update.isPending}
          onCancel={() => setEditing(false)}
          onSubmit={(body) =>
            update.mutate(body, {
              onSuccess: () => {
                toast.success("Project saved");
                setEditing(false);
              },
              onError: (error) => toast.error(error.message),
            })
          }
        />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold">{p.name}</h1>
        <Badge variant={p.status === "active" ? "default" : "outline"}>
          {STATUS_LABELS[p.status]}
        </Badge>
        <div className="ml-auto flex gap-2">
          <SaveTemplateDialog name={p.name} criteria={p.criteria} />
          <Button variant="outline" onClick={cloneProject} disabled={clone.isPending}>
            {clone.isPending ? "Cloning…" : "Clone"}
          </Button>
          <Button onClick={() => setEditing(true)}>Edit</Button>
        </div>
      </div>
      <p className="text-sm text-muted-foreground">
        Target {p.target_volume} companies · {scheduleText(p, org.data)}
        {p.members.length > 0 && ` · ${p.members.map((m) => m.full_name).join(", ")}`}
      </p>
      {proposed.data && proposed.data.length > 0 && (
        <p className="text-sm">
          <button
            type="button"
            className="font-medium underline underline-offset-4"
            onClick={() => {
              setCompanyFilter("new");
              setReviewClicks(reviewClicks + 1);
              setTab("companies");
            }}
          >
            {proposed.data.length} new {proposed.data.length === 1 ? "company" : "companies"} to
            review
          </button>
          <span className="text-muted-foreground">
            {" "}
            · move one to Monitoring or Priority to approve it
          </span>
        </p>
      )}
      <Tabs value={tab} onValueChange={(value) => setTab(String(value))}>
        <TabsList>
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="companies">Companies</TabsTrigger>
          <TabsTrigger value="vacancies">Vacancies</TabsTrigger>
          <TabsTrigger value="signals">Signals</TabsTrigger>
          <TabsTrigger value="runs">Runs</TabsTrigger>
          <TabsTrigger value="history">History</TabsTrigger>
        </TabsList>
        <TabsContent value="overview" className="pt-4">
          <Card>
            <CardHeader>
              <CardTitle>Criteria</CardTitle>
            </CardHeader>
            <CardContent>
              <CriteriaView criteria={p.criteria} />
            </CardContent>
          </Card>
        </TabsContent>
        <TabsContent value="companies" className="pt-4">
          {/* Keyed so each click on the review link reopens the tab on "new". */}
          <CompaniesTab key={reviewClicks} projectId={p.id} initialFilter={companyFilter} />
        </TabsContent>
        <TabsContent value="vacancies" className="pt-4">
          <VacanciesTab projectId={p.id} />
        </TabsContent>
        <TabsContent value="signals" className="pt-4">
          <SignalsTab projectId={p.id} />
        </TabsContent>
        <TabsContent value="runs" className="pt-4">
          <RunsTab
            projectId={p.id}
            defaultTarget={p.target_volume}
            initialRunId={params.get("run")}
          />
        </TabsContent>
        <TabsContent value="history" className="pt-4">
          <HistoryList scope="projects" id={p.id} />
        </TabsContent>
      </Tabs>
    </div>
  );
}
