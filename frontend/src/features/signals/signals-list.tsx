import { Badge } from "@/components/ui/badge";
import { SIGNAL_KIND_LABELS, type Signal } from "@/features/signals/api";
import { ExternalLink, safeHref } from "@/lib/links";
import { formatDate } from "@/lib/dates";

type Props = { signals: Signal[]; empty?: string };

// Dated news signals, newest first, each linked to its article.
export function SignalsList({ signals, empty }: Props) {
  if (signals.length === 0) {
    return empty ? <p className="text-sm text-muted-foreground">{empty}</p> : null;
  }
  return (
    <ul className="flex flex-col gap-2">
      {signals.map((signal) => {
        const href = safeHref(signal.source_url);
        return (
          <li key={signal.id} className="flex flex-wrap items-baseline gap-x-2 gap-y-1 text-sm">
            <Badge variant="outline">{SIGNAL_KIND_LABELS[signal.kind]}</Badge>
            <span className="text-xs text-muted-foreground tabular-nums">
              {formatDate(signal.published_at)}
            </span>
            <span>{signal.summary}</span>
            {href && (
              <span className="text-xs">
                <ExternalLink href={href}>source</ExternalLink>
              </span>
            )}
          </li>
        );
      })}
    </ul>
  );
}
