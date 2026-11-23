"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useCreateProject } from "@/features/projects/api";
import { ProjectForm } from "@/features/projects/project-form";
import { useTemplates } from "@/features/templates/api";

const BLANK = "blank";

export default function NewProjectPage() {
  const router = useRouter();
  const create = useCreateProject();
  const templates = useTemplates();
  const [templateId, setTemplateId] = useState(BLANK);
  const template = templates.data?.find((t) => t.id === templateId);
  const items = {
    [BLANK]: "Blank project",
    ...Object.fromEntries((templates.data ?? []).map((t) => [t.id, t.name])),
  };

  return (
    <div className="flex max-w-3xl flex-col gap-6">
      <h1 className="text-2xl font-semibold">New project</h1>
      {templates.data && templates.data.length > 0 && (
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="template">Start from template</Label>
          <Select
            items={items}
            value={templateId}
            onValueChange={(value) => value && setTemplateId(value)}
          >
            <SelectTrigger id="template" className="w-full sm:w-80">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {Object.entries(items).map(([id, label]) => (
                <SelectItem key={id} value={id}>
                  {label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <p className="text-xs text-muted-foreground">
            Fills in the criteria below; you can change anything before creating.
          </p>
        </div>
      )}
      <ProjectForm
        // Remounted on a template change so the form starts from its criteria.
        key={templateId}
        startCriteria={template?.criteria}
        submitLabel="Create project"
        busy={create.isPending}
        onCancel={() => router.push("/projects")}
        onSubmit={(values) =>
          // New projects always start active, so the form's status is not sent.
          create.mutate(
            {
              name: values.name,
              target_volume: values.target_volume,
              search_frequency: values.search_frequency,
              refresh_frequency: values.refresh_frequency,
              run_time: values.run_time,
              criteria: values.criteria,
            },
            {
              onSuccess: (project) => {
                toast.success("Project created");
                router.push(`/projects/${project.id}`);
              },
              onError: (error) => toast.error(error.message),
            },
          )
        }
      />
    </div>
  );
}
