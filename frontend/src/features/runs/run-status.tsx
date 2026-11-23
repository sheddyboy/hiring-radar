import { Badge } from "@/components/ui/badge";
import type { Run } from "@/features/runs/api";

const VARIANTS: Record<Run["status"], "default" | "secondary" | "outline" | "destructive"> = {
  queued: "outline",
  running: "secondary",
  done: "default",
  failed: "destructive",
  cancelled: "outline",
};

export function RunStatus({ status }: { status: Run["status"] }) {
  return <Badge variant={VARIANTS[status]}>{status}</Badge>;
}
