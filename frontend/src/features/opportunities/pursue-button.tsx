"use client";

import Link from "next/link";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { usePursue, useProjectOpportunities } from "@/features/opportunities/api";

type Props = { projectId: string } & ({ vacancyId: string } | { signalId: string });

// "Pursue" adds the role or the news to the project's pipeline; once pursued
// it links to the opportunity. Every row shares one cached opportunity list.
export function PursueButton(props: Props) {
  const { projectId } = props;
  const opportunities = useProjectOpportunities(projectId);
  const pursue = usePursue(projectId);
  const existing = opportunities.data?.find((o) =>
    "vacancyId" in props ? o.vacancy_id === props.vacancyId : o.signal_id === props.signalId,
  );

  if (existing) {
    return (
      <Link
        href={`/opportunities/${existing.id}`}
        className="text-sm font-medium underline-offset-4 hover:underline"
      >
        In pipeline
      </Link>
    );
  }

  function start() {
    const body =
      "vacancyId" in props ? { vacancy_id: props.vacancyId } : { signal_id: props.signalId };
    pursue.mutate(body, {
      onSuccess: () => toast.success("Added to the pipeline; working out the hiring manager"),
      onError: (error) => toast.error(error.message),
    });
  }

  return (
    <Button
      variant="outline"
      size="sm"
      disabled={opportunities.isPending || pursue.isPending}
      onClick={start}
    >
      {pursue.isPending ? "Adding…" : "Pursue"}
    </Button>
  );
}
