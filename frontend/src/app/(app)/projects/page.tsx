"use client";

import Link from "next/link";
import { useState } from "react";

import { buttonVariants } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { STATUS_LABELS, useProjects, type ProjectStatus } from "@/features/projects/api";
import { ProjectCard } from "@/features/projects/project-card";

const FILTERS = { all: "All statuses", ...STATUS_LABELS };

export default function ProjectsPage() {
  const [filter, setFilter] = useState<keyof typeof FILTERS>("active");
  const status = filter === "all" ? null : (filter as ProjectStatus);
  const projects = useProjects(status);

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center gap-3">
        <h1 className="text-2xl font-semibold">Projects</h1>
        <div className="ml-auto flex items-center gap-2">
          <Select
            items={FILTERS}
            value={filter}
            onValueChange={(value) => value && setFilter(value as keyof typeof FILTERS)}
          >
            <SelectTrigger aria-label="Filter by status">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {Object.entries(FILTERS).map(([value, label]) => (
                <SelectItem key={value} value={value}>
                  {label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Link href="/projects/new" className={buttonVariants()}>
            New project
          </Link>
        </div>
      </div>

      {projects.isPending && <p className="text-muted-foreground">Loading projects…</p>}
      {projects.error && <p className="text-destructive">{projects.error.message}</p>}
      {projects.data?.length === 0 && (
        <p className="text-muted-foreground">
          No projects here yet. Create one to describe a market to research.
        </p>
      )}
      {projects.data && projects.data.length > 0 && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {projects.data.map((project) => (
            <ProjectCard key={project.id} project={project} />
          ))}
        </div>
      )}
    </div>
  );
}
