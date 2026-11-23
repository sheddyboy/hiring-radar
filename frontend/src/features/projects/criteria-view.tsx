import { Badge } from "@/components/ui/badge";
import type { ProjectCriteria } from "@/features/projects/api";
import { CHOICE_FIELDS, LIST_FIELDS } from "@/features/projects/criteria-fields";

export function CriteriaView({ criteria }: { criteria: ProjectCriteria }) {
  // Fixed values show their labels; older projects may lack newer fields.
  const rows = [
    ...LIST_FIELDS.map(({ key, label }) => ({ key, label, items: criteria[key] ?? [] })),
    ...CHOICE_FIELDS.map(({ key, label, options }) => ({
      key,
      label,
      items: (criteria[key] ?? []).map((value) => options[value] ?? value),
    })),
  ].filter((row) => row.items.length > 0);
  return (
    <div className="flex flex-col gap-4">
      <p className="whitespace-pre-wrap">{criteria.description}</p>
      {rows.length > 0 && (
        <dl className="grid gap-3 sm:grid-cols-2">
          {rows.map(({ key, label, items }) => (
            <div key={key} className="flex flex-col gap-1.5">
              <dt className="text-sm text-muted-foreground">{label}</dt>
              <dd className="flex flex-wrap gap-1.5">
                {items.map((item) => (
                  <Badge key={item} variant="secondary">
                    {item}
                  </Badge>
                ))}
              </dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  );
}
