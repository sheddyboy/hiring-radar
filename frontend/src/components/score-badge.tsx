import { Badge } from "@/components/ui/badge";

// 0 to 100 score from fit or relevance scoring; 50 is the "worth a look" line.
export function ScoreBadge({ score }: { score: number | null }) {
  if (score === null) return <span className="text-muted-foreground">-</span>;
  const variant = score >= 75 ? "default" : score >= 50 ? "secondary" : "outline";
  return <Badge variant={variant}>{score}</Badge>;
}
