"use client";

import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import {
  STATUS_LABELS,
  type Project,
  type ProjectCreate,
  type ProjectCriteria,
  type ProjectStatus,
  type RefreshFrequency,
  type SearchFrequency,
} from "@/features/projects/api";
import { useOrgSchedule } from "@/features/settings/api";
import { ChoiceSelect } from "@/features/settings/choice-select";
import {
  DEFAULT,
  DISCOVERY_LABELS,
  REFRESH_LABELS,
  describeSchedule,
} from "@/features/settings/format";
import {
  CHOICE_FIELDS,
  GROUPS,
  LIST_FIELDS,
  splitList,
  type ChoiceField,
  type ListField,
} from "@/features/projects/criteria-fields";

export type ProjectFormValues = ProjectCreate & { status: ProjectStatus };

type Props = {
  initial?: Project;
  // Criteria to start a new project from, e.g. a saved template.
  startCriteria?: ProjectCriteria;
  submitLabel: string;
  busy: boolean;
  onSubmit: (values: ProjectFormValues) => void;
  onCancel?: () => void;
};

function startLists(criteria?: ProjectCriteria): Record<ListField, string> {
  return Object.fromEntries(
    LIST_FIELDS.map(({ key }) => [key, (criteria?.[key] ?? []).join(", ")]),
  ) as Record<ListField, string>;
}

function startChoices(criteria?: ProjectCriteria): Record<ChoiceField, string[]> {
  return Object.fromEntries(
    CHOICE_FIELDS.map(({ key }) => [key, [...(criteria?.[key] ?? [])]]),
  ) as Record<ChoiceField, string[]>;
}

function Choices({ field, value, onChange }: {
  field: (typeof CHOICE_FIELDS)[number];
  value: string[];
  onChange: (value: string[]) => void;
}) {
  return (
    <fieldset className="flex flex-col gap-1.5">
      <legend className="mb-1.5 text-sm font-medium">{field.label}</legend>
      <div className="flex flex-wrap gap-x-4 gap-y-2">
        {Object.entries(field.options).map(([option, label]) => {
          const id = `${field.key}-${option}`;
          return (
            <div key={option} className="flex items-center gap-2">
              <Checkbox
                id={id}
                checked={value.includes(option)}
                onCheckedChange={(checked) =>
                  onChange(checked === true ? [...value, option] : value.filter((v) => v !== option))
                }
              />
              <Label htmlFor={id} className="font-normal">
                {label}
              </Label>
            </div>
          );
        })}
      </div>
      <p className="text-xs text-muted-foreground">{field.hint}</p>
    </fieldset>
  );
}

function Field({ id, label, hint, children }: {
  id: string;
  label: string;
  hint?: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      {children}
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

export function ProjectForm({
  initial,
  startCriteria,
  submitLabel,
  busy,
  onSubmit,
  onCancel,
}: Props) {
  const start = initial?.criteria ?? startCriteria;
  // List fields are edited as comma separated text and split on submit.
  const [name, setName] = useState(initial?.name ?? "");
  const [description, setDescription] = useState(start?.description ?? "");
  const [targetVolume, setTargetVolume] = useState(String(initial?.target_volume ?? 100));
  const org = useOrgSchedule().data;
  const [frequency, setFrequency] = useState<SearchFrequency>(
    initial?.search_frequency ?? DEFAULT,
  );
  const [refresh, setRefresh] = useState<RefreshFrequency>(initial?.refresh_frequency ?? DEFAULT);
  // "default" or HH:MM; a custom time starts from the org's.
  const [runTime, setRunTime] = useState(initial?.run_time ?? DEFAULT);
  const orgTime = org?.run_time ?? "07:00";
  // "Org default (Daily at 07:00)" options show what the default is now.
  const orgLabel = (frequency: string | undefined) =>
    org && frequency
      ? `Org default (${describeSchedule(frequency, org.run_time, org.weekly_day)})`
      : "Org default";
  const [status, setStatus] = useState<ProjectStatus>(initial?.status ?? "active");
  const [lists, setLists] = useState(startLists(start));
  const [choices, setChoices] = useState(startChoices(start));

  function submit(event: FormEvent) {
    event.preventDefault();
    const criteria = {
      description: description.trim(),
      ...Object.fromEntries(LIST_FIELDS.map(({ key }) => [key, splitList(lists[key])])),
      ...choices,
    } as ProjectCreate["criteria"];
    onSubmit({
      name: name.trim(),
      target_volume: Number(targetVolume),
      search_frequency: frequency,
      refresh_frequency: refresh,
      run_time: runTime,
      status,
      criteria,
    });
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field id="name" label="Project name">
          <Input id="name" value={name} onChange={(e) => setName(e.target.value)} required />
        </Field>
        <Field id="target_volume" label="Target companies" hint="How many companies discovery aims for">
          <Input
            id="target_volume"
            type="number"
            min={1}
            value={targetVolume}
            onChange={(e) => setTargetVolume(e.target.value)}
            required
          />
        </Field>
        <Field
          id="frequency"
          label="Discovery frequency"
          hint="How often new companies are searched for and proposed for review"
        >
          <ChoiceSelect
            id="frequency"
            value={frequency}
            options={{ [DEFAULT]: orgLabel(org?.discovery_frequency), ...DISCOVERY_LABELS }}
            onChange={(value) => setFrequency(value as SearchFrequency)}
          />
        </Field>
        <Field
          id="refresh_frequency"
          label="Vacancy refresh"
          hint="How often monitored companies are checked for open roles"
        >
          <ChoiceSelect
            id="refresh_frequency"
            value={refresh}
            options={{ [DEFAULT]: orgLabel(org?.refresh_frequency), ...REFRESH_LABELS }}
            onChange={(value) => setRefresh(value as RefreshFrequency)}
          />
        </Field>
        <Field
          id="run_time"
          label="Run time (UK)"
          hint="When daily and weekly runs start; every 4 or 12 hours counts from it"
        >
          <div className="flex gap-2">
            <ChoiceSelect
              id="run_time"
              value={runTime === DEFAULT ? DEFAULT : "custom"}
              options={{ [DEFAULT]: `Org default (${orgTime})`, custom: "Own time" }}
              onChange={(value) => setRunTime(value === DEFAULT ? DEFAULT : orgTime)}
            />
            {runTime !== DEFAULT && (
              <Input
                aria-label="Own run time"
                type="time"
                value={runTime}
                onChange={(e) => setRunTime(e.target.value)}
                required
              />
            )}
          </div>
        </Field>
        {initial && (
          <Field id="status" label="Status">
            <Select
              items={STATUS_LABELS}
              value={status}
              onValueChange={(value) => value && setStatus(value as ProjectStatus)}
            >
              <SelectTrigger id="status" className="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {Object.entries(STATUS_LABELS).map(([value, label]) => (
                  <SelectItem key={value} value={value}>
                    {label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
        )}
      </div>

      <Field
        id="description"
        label="Market description"
        hint="Describe the companies to find, in plain words. Discovery and vacancy scoring both read this."
      >
        <Textarea
          id="description"
          rows={4}
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          required
        />
      </Field>

      {GROUPS.map((group) => (
        <section key={group} className="flex flex-col gap-3">
          <h3 className="text-sm font-semibold">{group}</h3>
          <div className="grid gap-4 sm:grid-cols-2">
            {LIST_FIELDS.filter((f) => f.group === group).map(({ key, label, hint }) => (
              <Field key={key} id={key} label={label} hint={`Comma separated; ${hint}`}>
                <Input
                  id={key}
                  value={lists[key]}
                  onChange={(e) => setLists({ ...lists, [key]: e.target.value })}
                />
              </Field>
            ))}
            {CHOICE_FIELDS.filter((f) => f.group === group).map((field) => (
              <Choices
                key={field.key}
                field={field}
                value={choices[field.key]}
                onChange={(value) => setChoices({ ...choices, [field.key]: value })}
              />
            ))}
          </div>
        </section>
      ))}

      <div className="flex gap-2">
        <Button type="submit" disabled={busy}>
          {busy ? "Saving…" : submitLabel}
        </Button>
        {onCancel && (
          <Button type="button" variant="outline" onClick={onCancel} disabled={busy}>
            Cancel
          </Button>
        )}
      </div>
    </form>
  );
}
