"use client";

import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { useDiscoveryPreview, type DiscoveryPreview } from "@/features/discovery/api";
import { checkLabel, strictnessNote } from "@/features/discovery/format";
import { dollars } from "@/features/spend/format";
import { isApiError } from "@/lib/api";
import { ExternalLink, safeHref } from "@/lib/links";

// Our compiled criteria come first: they decide what a run keeps, and the
// samples below cannot show whether they are too strict.
function Criteria({ preview }: { preview: DiscoveryPreview }) {
  const note = strictnessNote(preview.criteria.length);
  return (
    <section className="flex flex-col gap-2">
      <h3 className="font-semibold">Criteria every company must pass</h3>
      {preview.criteria.length > 0 && (
        <ol className="flex flex-col gap-2">
          {preview.criteria.map((criterion, index) => (
            <li
              key={criterion.description}
              className="flex items-start gap-2 rounded-lg border bg-muted/40 p-2.5"
            >
              <span className="mt-0.5 text-xs tabular-nums text-muted-foreground">{index + 1}</span>
              <span className="flex-1 text-sm">{criterion.description}</span>
              <Badge variant="outline" className="shrink-0">
                {checkLabel(criterion.checks)}
              </Badge>
            </li>
          ))}
        </ol>
      )}
      {note && <p className="text-sm text-amber-700 dark:text-amber-400">{note}</p>}
      {preview.rules_dropped > 0 && (
        <p className="text-sm text-muted-foreground">
          {preview.rules_dropped === 1 ? "1 rule was" : `${preview.rules_dropped} rules were`} left
          out because the project lists no growth signals, competitors or keywords for it. Add
          growth signals to the targeting to require growth.
        </p>
      )}
      {preview.plan_fallback && (
        <p className="text-sm text-amber-700 dark:text-amber-400">
          The criteria could not be compiled, so the project description is used as the query.
        </p>
      )}
      <div className="flex flex-col gap-0.5">
        <h4 className="text-xs font-medium text-muted-foreground">Search query</h4>
        <p className="text-sm">{preview.query}</p>
      </div>
      <p className="text-xs text-muted-foreground">
        &ldquo;Find companies with these criteria&rdquo; sends Exa exactly this search. If the
        targeting changes first, or a day passes, the run compiles a new one. To change the
        criteria, edit the project&apos;s targeting.
      </p>
    </section>
  );
}

function Samples({ preview }: { preview: DiscoveryPreview }) {
  return (
    <section className="flex flex-col gap-2 border-t pt-3">
      <h3 className="font-semibold">Sample companies for the query</h3>
      <p className="text-xs text-muted-foreground">
        Exa matched these to the query alone, not to the criteria above or our checks, so a run
        may keep fewer of them, or none.
      </p>
      {preview.samples.length === 0 ? (
        <p className="text-sm text-muted-foreground">Exa returned no samples.</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {preview.samples.map((company, index) => {
            const href = safeHref(company.url);
            return (
              <li key={company.url ?? index} className="flex flex-col gap-0.5">
                <span className="flex flex-wrap items-baseline gap-x-2">
                  <span className="font-medium">{company.name ?? "Unnamed company"}</span>
                  {href && company.domain && <ExternalLink href={href}>{company.domain}</ExternalLink>}
                  {company.location && (
                    <span className="text-xs text-muted-foreground">{company.location}</span>
                  )}
                </span>
                {company.description && (
                  <span className="text-xs text-muted-foreground">{company.description}</span>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {preview.exa_criteria.length > 0 && (
        <details className="text-xs text-muted-foreground">
          <summary className="cursor-pointer">How Exa read the query on its own</summary>
          <ul className="mt-1 list-disc pl-4">
            {preview.exa_criteria.map((text) => (
              <li key={text}>{text}</li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

type Props = {
  projectId: string;
  // How many companies a run from here asks for: the "Companies to find" box.
  target: number;
  // False while a discovery run is active or the target is not a whole number.
  canRun: boolean;
  onRun: (previewId: string) => void;
};

// "Preview search": shows what discovery would ask Exa before spending on a
// run, and can start that run with exactly these criteria.
export function PreviewDialog({ projectId, target, canRun, onRun }: Props) {
  const [open, setOpen] = useState(false);
  const preview = useDiscoveryPreview(projectId);

  function onOpenChange(next: boolean) {
    setOpen(next);
    if (next) preview.mutate();
    else preview.reset();
  }

  const error = preview.error;
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogTrigger render={<Button variant="outline" />}>Preview search</DialogTrigger>
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Discovery preview</DialogTitle>
          <DialogDescription>
            What a discovery run would ask Exa for this project. Check the criteria: a run keeps
            only companies that pass every one.
          </DialogDescription>
        </DialogHeader>
        {preview.isPending && <p className="text-muted-foreground">Compiling the search…</p>}
        {error && (
          <p className="text-destructive">
            {isApiError(error) && error.status === 409
              ? error.message
              : `Preview failed: ${error.message}`}
          </p>
        )}
        {preview.data && (
          <>
            <Criteria preview={preview.data} />
            <Samples preview={preview.data} />
            <p className="text-xs text-muted-foreground">
              This preview cost {dollars(preview.data.cost_dollars)}
              {preview.data.cost_source === "estimate" ? " (our estimate)" : ""}.
            </p>
            <div className="flex flex-col gap-1.5 border-t pt-3">
              <Button
                className="self-start"
                disabled={!canRun}
                onClick={() => {
                  onRun(preview.data.preview_id);
                  onOpenChange(false);
                }}
              >
                Find {target > 0 ? target : ""} companies with these criteria
              </Button>
              {!canRun && (
                <p className="text-xs text-muted-foreground">
                  Wait for the running discovery to finish, or set a whole number of companies to
                  find.
                </p>
              )}
            </div>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
