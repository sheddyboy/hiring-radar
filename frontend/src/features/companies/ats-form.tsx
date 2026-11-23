"use client";

import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  ATS_LABELS,
  useSetAts,
  type AtsProvider,
  type CompanyDetail,
} from "@/features/companies/api";

export function AtsForm({ company }: { company: CompanyDetail }) {
  const setAts = useSetAts(company.id);
  const [provider, setProvider] = useState<AtsProvider>(
    (company.ats_provider as AtsProvider | null) ?? "greenhouse",
  );
  const [board, setBoard] = useState(company.ats_board ?? "");
  const [error, setError] = useState<string | null>(null);

  function save(body: { ats_provider: AtsProvider | null; ats_board: string | null }, done: string) {
    setError(null);
    setAts.mutate(body, {
      onSuccess: () => {
        toast.success(done);
        if (body.ats_board === null) setBoard("");
      },
      onError: (err) => setError(err.message),
    });
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    save({ ats_provider: provider, ats_board: board.trim() }, "ATS board saved");
  }

  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm">
        {company.ats_provider && company.ats_board ? (
          <>
            Current board: <strong>{ATS_LABELS[company.ats_provider as AtsProvider] ?? company.ats_provider}</strong>{" "}
            <code className="rounded bg-muted px-1">{company.ats_board}</code>
          </>
        ) : (
          <span className="text-muted-foreground">
            None yet: the next vacancy refresh will detect or probe for one.
          </span>
        )}
      </p>
      <form onSubmit={submit} className="flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="ats-provider">Provider</Label>
          <Select
            items={ATS_LABELS}
            value={provider}
            onValueChange={(value) => value && setProvider(value as AtsProvider)}
          >
            <SelectTrigger id="ats-provider" className="w-36">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {Object.entries(ATS_LABELS).map(([value, label]) => (
                <SelectItem key={value} value={value}>
                  {label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="ats-board">Board</Label>
          <Input
            id="ats-board"
            className="w-56"
            placeholder="e.g. sumup"
            value={board}
            onChange={(e) => setBoard(e.target.value)}
            required
          />
        </div>
        <Button type="submit" disabled={setAts.isPending}>
          Save
        </Button>
        {company.ats_provider && (
          <Button
            type="button"
            variant="outline"
            disabled={setAts.isPending}
            onClick={() => save({ ats_provider: null, ats_board: null }, "ATS board cleared")}
          >
            Clear
          </Button>
        )}
      </form>
      {error && <p className="text-sm text-destructive">{error}</p>}
      <p className="text-xs text-muted-foreground">
        The board is the name in the job board URL, e.g. <code>boards.greenhouse.io/sumup</code> is
        Greenhouse <code>sumup</code>. For Teamtailor, use the name in <code>sokin.teamtailor.com</code>{" "}
        or the careers site host, e.g. <code>careers.sokin.com</code>. For Workable, use the name
        in <code>apply.workable.com/withplum</code>. A wrong board shows up as a
        fetch failure in the next refresh.
      </p>
    </div>
  );
}
