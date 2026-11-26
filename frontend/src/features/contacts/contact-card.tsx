"use client";

import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { OptionSelect } from "@/features/companies/option-select";
import {
  SOURCE_LABELS,
  useChooseContact,
  useCompanyContacts,
  useFindContact,
  useRemoveContact,
  type Contact,
} from "@/features/contacts/api";
import type { OpportunityDetail } from "@/features/opportunities/api";
import { useMe } from "@/lib/auth";

function Person({ contact }: { contact: Contact }) {
  return (
    <div className="flex flex-col gap-1">
      <p className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{contact.full_name}</span>
        <Badge variant="outline">{SOURCE_LABELS[contact.source] ?? contact.source}</Badge>
      </p>
      <p className="text-muted-foreground">{contact.job_title}</p>
      {/* Plain text: sending goes through the approval queue, never mailto. */}
      <p className="tabular-nums">{contact.email}</p>
    </div>
  );
}

// Two clicks, so a person is never erased by accident.
function RemoveButton({ contact, companyId }: { contact: Contact; companyId: string }) {
  const remove = useRemoveContact(companyId);
  const [armed, setArmed] = useState(false);
  if (!armed) {
    return (
      <Button variant="outline" size="sm" onClick={() => setArmed(true)}>
        Remove
      </Button>
    );
  }
  return (
    <Button
      variant="destructive"
      size="sm"
      disabled={remove.isPending}
      onClick={() =>
        remove.mutate(contact.id, {
          onSuccess: () => toast.success("Contact removed"),
          onError: (error) => toast.error(error.message),
          onSettled: () => setArmed(false),
        })
      }
    >
      {remove.isPending ? "Removing…" : "Confirm remove"}
    </Button>
  );
}

function Picker({ o, people }: { o: OpportunityDetail; people: Contact[] }) {
  const choose = useChooseContact(o.id, o.company_id);
  const items = Object.fromEntries(
    people.map((p) => [p.id, `${p.full_name}, ${p.job_title}`]),
  ) as Record<string, string>;
  if (people.length < 2 || !o.contact) return null;
  return (
    <div className="flex items-center gap-2">
      <span className="text-muted-foreground">Other people found</span>
      <OptionSelect
        className="w-full max-w-md"
        items={items}
        value={o.contact.id}
        onChange={(id) =>
          id !== o.contact?.id &&
          choose.mutate(id, { onError: (error) => toast.error(error.message) })
        }
      />
    </div>
  );
}

function people(count: number): string {
  return `${count} ${count === 1 ? "person" : "people"}`;
}

// The person holding the hiring manager role. Shown only when people
// features are on for this org (a demo org with the setting on).
export function ContactCard({ o }: { o: OpportunityDetail }) {
  const me = useMe(true);
  const allowed = me.data?.people_features ?? false;
  const find = useFindContact(o.id, o.company_id);
  const stored = useCompanyContacts(o.company_id, allowed);
  if (!allowed) return null;

  const role = o.hiring_manager_role;
  const nobody = find.data && find.data.found.length === 0;

  function lookup() {
    find.mutate(undefined, {
      onSuccess: (result) =>
        result.found.length > 0
          ? toast.success(`Found ${people(result.found.length)} at ${o.company_name}`)
          : toast.info(`Nobody found holding ${role}`),
      onError: (error) => toast.error(error.message),
    });
  }

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
        <CardTitle>Contact</CardTitle>
        <div className="flex gap-2">
          {o.contact && <RemoveButton contact={o.contact} companyId={o.company_id} />}
          <Button
            variant={o.contact ? "outline" : "default"}
            size="sm"
            disabled={!role || find.isPending || Boolean(o.contact_blocked)}
            onClick={lookup}
          >
            {find.isPending ? "Looking…" : o.contact ? "Look again" : "Find contact"}
          </Button>
        </div>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        {o.contact_blocked && (
          <p
            role="alert"
            className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-amber-900 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-200"
          >
            {o.contact_blocked}. Nobody here may be contacted: lookups are off and outreach will be
            blocked.
          </p>
        )}
        {o.contact ? (
          <Person contact={o.contact} />
        ) : (
          <p className="text-muted-foreground">
            {!role
              ? "Work out the likely hiring manager first."
              : nobody
                ? `Nobody found holding ${role}.`
                : `Find the person holding ${role} at ${o.company_name}.`}
          </p>
        )}
        {find.error && <p className="text-destructive">{find.error.message}</p>}
        <Picker o={o} people={stored.data ?? []} />
        <p className="text-xs text-muted-foreground">
          Demo only: people come from a fictional provider and exist only in the demo org.
        </p>
      </CardContent>
    </Card>
  );
}
