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
import type { ProjectCriteria } from "@/features/projects/api";
import { useCreateTemplate, useTemplates, useUpdateTemplate } from "@/features/templates/api";
import { isApiError } from "@/lib/api";

// Saves a project's criteria as an org-wide template. A taken name is never
// overwritten silently: the user confirms replacing that template's criteria.
export function SaveTemplateDialog({ name, criteria }: { name: string; criteria: ProjectCriteria }) {
  const templates = useTemplates();
  const create = useCreateTemplate();
  const update = useUpdateTemplate();
  const [open, setOpen] = useState(false);
  const [templateName, setTemplateName] = useState(name);
  const [replaceId, setReplaceId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const busy = create.isPending || update.isPending;

  function change(next: boolean) {
    setOpen(next);
    if (next) {
      setTemplateName(name);
      setReplaceId(null);
      setError(null);
    }
  }

  function saved(message: string) {
    toast.success(message);
    change(false);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    const trimmed = templateName.trim();
    if (replaceId) {
      update.mutate(
        { id: replaceId, body: { criteria } },
        { onSuccess: () => saved(`Replaced the criteria of ${trimmed}`), onError: (e) => setError(e.message) },
      );
      return;
    }
    create.mutate(
      { name: trimmed, criteria },
      {
        onSuccess: () => saved(`Saved template ${trimmed}`),
        onError: (e) => {
          const existing = templates.data?.find((t) => t.name === trimmed);
          if (isApiError(e) && e.status === 409 && existing) {
            setReplaceId(existing.id);
          } else {
            setError(e.message);
          }
        },
      },
    );
  }

  return (
    <Dialog open={open} onOpenChange={change}>
      <DialogTrigger render={<Button variant="outline" />}>Save as template</DialogTrigger>
      <DialogContent>
        <form onSubmit={submit} className="flex flex-col gap-4">
          <DialogHeader>
            <DialogTitle>Save as template</DialogTitle>
            <DialogDescription>
              Saves this project&apos;s criteria for anyone in your organisation to start a new
              project from. Target volume and frequencies are not included.
            </DialogDescription>
          </DialogHeader>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="template-name">Template name</Label>
            <Input
              id="template-name"
              value={templateName}
              onChange={(e) => {
                setTemplateName(e.target.value);
                setReplaceId(null);
              }}
              required
            />
          </div>
          {replaceId && (
            <p className="text-sm">
              A template with this name exists. Replace its criteria with this project&apos;s?
            </p>
          )}
          {error && <p className="text-sm text-destructive">{error}</p>}
          <DialogFooter>
            <Button type="submit" disabled={busy || !templateName.trim()}>
              {busy ? "Saving…" : replaceId ? "Replace criteria" : "Save template"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
