import { Badge } from "@/components/ui/badge";
import { STAGE_LABELS, type Stage } from "@/features/opportunities/api";

// Colours by how far along the conversation is.
const STAGE_CLASSES: Record<Stage, string> = {
  open: "",
  contacted: "border-sky-300 bg-sky-50 text-sky-900 dark:border-sky-800 dark:bg-sky-950/40 dark:text-sky-200",
  engaged:
    "border-emerald-300 bg-emerald-50 text-emerald-900 dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-200",
  meeting:
    "border-emerald-500 bg-emerald-100 text-emerald-950 dark:border-emerald-600 dark:bg-emerald-900/50 dark:text-emerald-100",
  nurture:
    "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200",
  won: "border-emerald-600 bg-emerald-600 text-white dark:bg-emerald-700",
  lost: "text-muted-foreground",
};

export function StageBadge({ stage }: { stage: Stage }) {
  return (
    <Badge variant="outline" className={STAGE_CLASSES[stage]}>
      {STAGE_LABELS[stage]}
    </Badge>
  );
}
