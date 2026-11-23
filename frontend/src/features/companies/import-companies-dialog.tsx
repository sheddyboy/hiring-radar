"use client";

import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  useImportCompanies,
  type ImportResult,
  type ImportStatus,
} from "@/features/companies/api";
import { COMPANY_STATUS_LABELS } from "@/features/companies/labels";
import { OptionSelect } from "@/features/companies/option-select";

const STATUSES: Record<ImportStatus, string> = {
  new: COMPANY_STATUS_LABELS.new,
  researching: COMPANY_STATUS_LABELS.researching,
  monitoring: COMPANY_STATUS_LABELS.monitoring,
  priority: COMPANY_STATUS_LABELS.priority,
};
// Matches the API limit on the posted text.
const MAX_CHARS = 1_000_000;

function Summary({ result }: { result: ImportResult }) {
  return (
    <div className="flex flex-col gap-2 text-sm">
      <p>
        Added {result.added}. Already in project {result.already_in_project}. Excluded{" "}
        {result.excluded}.
      </p>
      {result.enrich_queued && (
        <p className="text-muted-foreground">
          Filling in their details now: see the Runs tab for progress.
        </p>
      )}
      {result.skipped.length > 0 && (
        <ul className="max-h-60 overflow-y-auto rounded-md border p-2 text-muted-foreground">
          {result.skipped.map((skip) => (
            <li key={`${skip.row}-${skip.value}`}>
              Row {skip.row}
              {skip.value && <span className="text-foreground"> {skip.value}</span>}: {skip.reason}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function ImportCompaniesDialog({ projectId }: { projectId: string }) {
  const upload = useImportCompanies(projectId);
  const [open, setOpen] = useState(false);
  const [file, setFile] = useState<{ name: string; text: string } | null>(null);
  const [status, setStatus] = useState<ImportStatus>("new");
  const [result, setResult] = useState<ImportResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  function change(next: boolean) {
    setOpen(next);
    if (!next) {
      setFile(null);
      setStatus("new");
      setResult(null);
      setError(null);
    }
  }

  async function pick(picked: File | undefined) {
    setError(null);
    setResult(null);
    if (!picked) return setFile(null);
    const text = await picked.text();
    if (text.length > MAX_CHARS) {
      setFile(null);
      return setError("The file is too large; split it into lists of at most 1000 companies.");
    }
    setFile({ name: picked.name, text });
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!file) return;
    setError(null);
    upload.mutate(
      { csv: file.text, status },
      {
        onSuccess: (res) => {
          toast.success(`Added ${res.added} ${res.added === 1 ? "company" : "companies"}`);
          setResult(res);
        },
        onError: (err) => setError(err.message),
      },
    );
  }

  return (
    <Dialog open={open} onOpenChange={change}>
      <DialogTrigger render={<Button variant="outline" />}>Upload list</DialogTrigger>
      <DialogContent>
        <form onSubmit={submit} className="flex flex-col gap-4">
          <DialogHeader>
            <DialogTitle>Upload a company list</DialogTitle>
            <DialogDescription>
              A CSV with a header row. It needs a name column and a domain or website column;
              careers URL, LinkedIn URL, HQ location and sector are read if present. Companies
              already in the project keep their status, and excluded companies are skipped.
            </DialogDescription>
          </DialogHeader>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="import-file">CSV file</Label>
            <Input
              id="import-file"
              type="file"
              accept=".csv,text/csv"
              onChange={(e) => pick(e.target.files?.[0])}
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="import-status">Add as</Label>
            <OptionSelect id="import-status" items={STATUSES} value={status} onChange={setStatus} />
            <p className="text-xs text-muted-foreground">
              Monitoring and Priority count as approved, so the next refresh checks their roles.
            </p>
          </div>
          {error && <p className="text-sm text-destructive">{error}</p>}
          {result && <Summary result={result} />}
          <DialogFooter>
            {result ? (
              <Button type="button" onClick={() => change(false)}>
                Done
              </Button>
            ) : (
              <Button type="submit" disabled={!file || upload.isPending}>
                {upload.isPending ? "Uploading…" : "Upload"}
              </Button>
            )}
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
