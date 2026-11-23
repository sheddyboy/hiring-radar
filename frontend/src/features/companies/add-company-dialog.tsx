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
import { useAddCompany } from "@/features/companies/api";

const EMPTY = { name: "", domain: "", website: "", careers_url: "" };

export function AddCompanyDialog({ projectId }: { projectId: string }) {
  const add = useAddCompany(projectId);
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState(EMPTY);
  const [error, setError] = useState<string | null>(null);

  function change(open: boolean) {
    setOpen(open);
    if (!open) {
      setValues(EMPTY);
      setError(null);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    add.mutate(
      {
        name: values.name.trim(),
        domain: values.domain.trim(),
        website: values.website.trim() || null,
        careers_url: values.careers_url.trim() || null,
      },
      {
        onSuccess: (company) => {
          toast.success(`Added ${company.name}`);
          change(false);
        },
        // Exclusions (422) and duplicates (409) come back as readable details.
        onError: (err) => setError(err.message),
      },
    );
  }

  const field = (key: keyof typeof EMPTY, label: string, required = false) => (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={`company-${key}`}>{label}</Label>
      <Input
        id={`company-${key}`}
        value={values[key]}
        required={required}
        onChange={(e) => setValues({ ...values, [key]: e.target.value })}
      />
    </div>
  );

  return (
    <Dialog open={open} onOpenChange={change}>
      <DialogTrigger render={<Button variant="outline" />}>Add company</DialogTrigger>
      <DialogContent>
        <form onSubmit={submit} className="flex flex-col gap-4">
          <DialogHeader>
            <DialogTitle>Add a company</DialogTitle>
            <DialogDescription>
              It joins this project as New. The domain can be a full URL; it is stored as the
              company&apos;s main domain.
            </DialogDescription>
          </DialogHeader>
          {field("name", "Name", true)}
          {field("domain", "Domain", true)}
          {field("website", "Website (optional)")}
          {field("careers_url", "Careers page (optional)")}
          {error && <p className="text-sm text-destructive">{error}</p>}
          <DialogFooter>
            <Button type="submit" disabled={add.isPending}>
              {add.isPending ? "Adding…" : "Add company"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
