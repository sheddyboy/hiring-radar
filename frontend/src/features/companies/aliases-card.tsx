"use client";

import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  ALIAS_KIND_LABELS,
  useAddAlias,
  useRemoveAlias,
  type Alias,
  type AliasKind,
  type CompanyDetail,
} from "@/features/companies/api";
import { OptionSelect } from "@/features/companies/option-select";

const KINDS: Record<AliasKind, string> = {
  brand: ALIAS_KIND_LABELS.brand,
  subsidiary: ALIAS_KIND_LABELS.subsidiary,
};

// Two clicks to remove, without a browser confirm(): a removed alias lets the
// domain become a separate company again.
function RemoveButton({ companyId, alias }: { companyId: string; alias: Alias }) {
  const remove = useRemoveAlias(companyId);
  const [armed, setArmed] = useState(false);
  if (!armed) {
    return (
      <Button variant="ghost" size="sm" onClick={() => setArmed(true)}>
        Remove
      </Button>
    );
  }
  return (
    <span className="flex gap-1">
      <Button
        variant="destructive"
        size="sm"
        disabled={remove.isPending}
        onClick={() =>
          remove.mutate(alias.alias_domain, {
            onSuccess: () => toast.success(`Removed ${alias.alias_domain}`),
            onError: (err) => {
              toast.error(err.message);
              setArmed(false);
            },
          })
        }
      >
        Confirm
      </Button>
      <Button variant="ghost" size="sm" onClick={() => setArmed(false)}>
        Cancel
      </Button>
    </span>
  );
}

function AddAliasForm({ companyId }: { companyId: string }) {
  const add = useAddAlias(companyId);
  const [domain, setDomain] = useState("");
  const [kind, setKind] = useState<AliasKind>("brand");
  const [error, setError] = useState<string | null>(null);

  function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    add.mutate(
      { alias_domain: domain.trim(), kind },
      {
        onSuccess: () => {
          toast.success(`Added ${domain.trim()}`);
          setDomain("");
        },
        // Own domain (422) and domains of other companies (409) come back readable.
        onError: (err) => setError(err.message),
      },
    );
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-2">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="alias-domain">Domain or URL</Label>
          <Input
            id="alias-domain"
            className="w-64"
            value={domain}
            onChange={(e) => {
              setDomain(e.target.value);
              setError(null);
            }}
            required
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="alias-kind">Kind</Label>
          <OptionSelect id="alias-kind" items={KINDS} value={kind} onChange={setKind} />
        </div>
        <Button type="submit" disabled={add.isPending}>
          Add
        </Button>
      </div>
      {error && <p className="text-sm text-destructive">{error}</p>}
    </form>
  );
}

export function AliasesCard({ company }: { company: CompanyDetail }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Other domains</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <p className="text-sm text-muted-foreground">
          Brand and subsidiary domains that belong to {company.name}. Discovery, manual adds and
          uploads treat them as this company, so it is never listed twice.
        </p>
        {company.aliases.length === 0 ? (
          <p className="text-sm text-muted-foreground">No other domains yet.</p>
        ) : (
          <ul className="flex flex-col gap-1">
            {company.aliases.map((alias) => (
              <li key={alias.alias_domain} className="flex items-center gap-2 text-sm">
                <span className="font-medium">{alias.alias_domain}</span>
                <Badge variant="outline">{ALIAS_KIND_LABELS[alias.kind]}</Badge>
                <span className="ml-auto">
                  <RemoveButton companyId={company.id} alias={alias} />
                </span>
              </li>
            ))}
          </ul>
        )}
        <AddAliasForm companyId={company.id} />
      </CardContent>
    </Card>
  );
}
