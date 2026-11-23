"use client";

import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { STATUS_LABELS, type Project } from "@/features/projects/api";
import { useOrgSchedule } from "@/features/settings/api";
import { scheduleText } from "@/features/settings/format";

export function ProjectCard({ project }: { project: Project }) {
  const org = useOrgSchedule();
  return (
    <Link href={`/projects/${project.id}`} className="block">
      <Card className="h-full transition-colors hover:bg-muted/50">
        <CardHeader>
          <div className="flex items-start justify-between gap-2">
            <CardTitle>{project.name}</CardTitle>
            <Badge variant={project.status === "active" ? "default" : "outline"}>
              {STATUS_LABELS[project.status]}
            </Badge>
          </div>
          <CardDescription className="line-clamp-2">{project.criteria.description}</CardDescription>
          <p className="text-xs text-muted-foreground">
            Target {project.target_volume} companies · {scheduleText(project, org.data)}
          </p>
        </CardHeader>
      </Card>
    </Link>
  );
}
