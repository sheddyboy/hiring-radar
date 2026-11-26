"use client";

import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { OptionSelect } from "@/features/companies/option-select";
import type { OpportunityDetail } from "@/features/opportunities/api";
import {
  useClassifyAgain,
  useDeleteReply,
  useExamples,
  usePasteReply,
  useSetClass,
  type Reply,
  type ReplyClass,
} from "@/features/replies/api";
import {
  CLASS_CLASSES,
  CLASS_LABELS,
  effectsLine,
  isFresh,
  needsCheck,
  suggestedCall,
} from "@/features/replies/format";
import { useAddCall } from "@/features/tasks/api";
import { useMe } from "@/lib/auth";
import { formatDate } from "@/lib/dates";

function today(): string {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function PasteForm({ o, demo }: { o: OpportunityDetail; demo: boolean }) {
  const paste = usePasteReply(o.id, o.project_id);
  const examples = useExamples(demo);
  const [body, setBody] = useState("");
  const [received, setReceived] = useState(today());
  const ready = body.trim().length >= 2;

  function add() {
    paste.mutate(
      { body: body.trim(), received_on: received },
      {
        onSuccess: () => {
          setBody("");
          setReceived(today());
        },
        onError: (error) => toast.error(error.message),
      },
    );
  }

  const items = Object.fromEntries((examples.data ?? []).map((e) => [e.key, e.label]));
  return (
    <div className="flex flex-col gap-2 rounded-lg border border-dashed p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Label htmlFor={`reply-${o.id}`}>Paste their reply</Label>
        {demo && examples.data && examples.data.length > 0 && (
          <OptionSelect
            className="w-52"
            items={{ none: "Use an example…", ...items }}
            value="none"
            onChange={(key) => {
              const found = examples.data?.find((e) => e.key === key);
              if (found) setBody(found.text);
            }}
          />
        )}
      </div>
      <Textarea
        id={`reply-${o.id}`}
        rows={4}
        maxLength={5000}
        placeholder="Paste the email they sent back. It stays in this workspace."
        value={body}
        onChange={(e) => setBody(e.target.value)}
      />
      <div className="flex flex-wrap items-center gap-2">
        <Label htmlFor={`received-${o.id}`} className="text-muted-foreground">
          Received
        </Label>
        <Input
          id={`received-${o.id}`}
          type="date"
          className="w-40"
          max={today()}
          value={received}
          onChange={(e) => setReceived(e.target.value)}
        />
        <Button size="sm" className="ml-auto" disabled={!ready || paste.isPending} onClick={add}>
          {paste.isPending ? "Adding…" : "Add and classify"}
        </Button>
      </div>
    </div>
  );
}

function CallFromSuggestion({ r, o }: { r: Reply; o: OpportunityDetail }) {
  const suggestion = suggestedCall(r);
  const add = useAddCall(o.id);
  const [open, setOpen] = useState(false);
  const [due, setDue] = useState(suggestion?.due_on ?? "");
  const [note, setNote] = useState(suggestion?.note ?? "");
  if (!suggestion) return null;
  if (!open) {
    return (
      <Button size="sm" variant="outline" onClick={() => setOpen(true)}>
        Add call task
      </Button>
    );
  }
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Input
        type="date"
        aria-label="Call due on"
        className="w-40"
        value={due}
        onChange={(e) => setDue(e.target.value)}
      />
      <Input
        aria-label="Note for yourself"
        className="w-64"
        maxLength={200}
        value={note}
        onChange={(e) => setNote(e.target.value)}
      />
      <Button
        size="sm"
        disabled={!due || add.isPending}
        onClick={() =>
          add.mutate(
            { due_on: due, note: note.trim() || null },
            {
              onSuccess: () => {
                toast.success("Call task added");
                setOpen(false);
              },
              onError: (error) => toast.error(error.message),
            },
          )
        }
      >
        Add
      </Button>
      <Button size="sm" variant="ghost" onClick={() => setOpen(false)}>
        Cancel
      </Button>
    </div>
  );
}

function ReplyItem({ r, o, reading }: { r: Reply; o: OpportunityDetail; reading: boolean }) {
  const setClass = useSetClass(r.id, o.project_id);
  const again = useClassifyAgain(r.id, o.project_id);
  const remove = useDeleteReply(r.id, o.project_id);
  const [expanded, setExpanded] = useState(false);
  const [armed, setArmed] = useState(false);
  const effects = effectsLine(r);
  const waiting = !r.reply_class && (reading || isFresh(r));
  const long = r.body.split("\n").length > 3 || r.body.length > 240;

  function change(next: ReplyClass) {
    setClass.mutate(next, {
      onSuccess: (saved) =>
        toast.success(
          [`Changed to ${CLASS_LABELS[next]}`, effectsLine(saved)].filter(Boolean).join(". "),
        ),
      onError: (error) => toast.error(error.message),
    });
  }

  return (
    <li className="flex flex-col gap-2 rounded-lg border p-3">
      <div className="flex flex-wrap items-center gap-2">
        {r.reply_class ? (
          <Badge variant="outline" className={CLASS_CLASSES[r.reply_class]}>
            {CLASS_LABELS[r.reply_class]}
          </Badge>
        ) : (
          <Badge variant="outline">{waiting ? "Reading the reply…" : "Not classified"}</Badge>
        )}
        {needsCheck(r) && !waiting && (
          <Badge
            variant="outline"
            className="border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-200"
          >
            Check this
          </Badge>
        )}
        <span className="text-xs text-muted-foreground">
          Received {formatDate(r.received_on)}
          {r.source === "consultant" ? " · class set by a consultant" : ""}
          {r.source === "llm" && r.confidence ? ` · ${r.confidence} confidence` : ""}
        </span>
        <div className="ml-auto flex items-center gap-2">
          {!r.reply_class && !waiting && (
            <Button
              size="sm"
              variant="outline"
              disabled={again.isPending}
              onClick={() =>
                again.mutate(undefined, { onError: (error) => toast.error(error.message) })
              }
            >
              Classify
            </Button>
          )}
          {setClass.isPending && (
            <span className="text-xs text-muted-foreground" aria-live="polite">
              Applying…
            </span>
          )}
          {!waiting && (
            <OptionSelect<string>
              className="w-40"
              items={r.reply_class ? CLASS_LABELS : { none: "Choose a class…", ...CLASS_LABELS }}
              value={r.reply_class ?? "none"}
              onChange={(next) => {
                if (next !== "none" && next !== r.reply_class) change(next as ReplyClass);
              }}
            />
          )}
        </div>
      </div>
      <div>
        {/* Padding on the wrapper, so the clamp never shows a sliver of the next line. */}
        <div className="rounded-md bg-muted/40 p-2">
          <p
            className={`whitespace-pre-wrap text-sm leading-relaxed ${expanded ? "" : "line-clamp-3"}`}
          >
            {r.body}
          </p>
        </div>
        {long && (
          <button
            type="button"
            className="text-xs text-muted-foreground underline underline-offset-4"
            onClick={() => setExpanded(!expanded)}
          >
            {expanded ? "Show less" : "Show all"}
          </button>
        )}
      </div>
      {effects && <p className="text-sm font-medium">{effects}</p>}
      {r.reason && <p className="text-sm text-muted-foreground">{r.reason}</p>}
      {r.next_step && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span>
            <span className="text-muted-foreground">Next: </span>
            {r.next_step}
          </span>
          <CallFromSuggestion r={r} o={o} />
        </div>
      )}
      <div>
        <Button
          size="sm"
          variant={armed ? "destructive" : "ghost"}
          disabled={remove.isPending}
          onBlur={() => setArmed(false)}
          onClick={() => {
            if (!armed) {
              setArmed(true);
              return;
            }
            remove.mutate(undefined, {
              onSuccess: () => toast.success("Reply deleted"),
              onError: (error) => toast.error(error.message),
            });
          }}
        >
          {armed ? "Click again to delete" : "Delete reply"}
        </Button>
      </div>
    </li>
  );
}

// Replies a consultant pastes in (no inbox connection). The AI reads each
// one; the class moves the stage and stops or pauses follow-ups, and a
// consultant can change it in one click. People features only.
export function RepliesCard({ o, reading }: { o: OpportunityDetail; reading: boolean }) {
  const me = useMe(true);
  const people = me.data?.people_features ?? false;
  if (!people) return null;
  const sent = o.draft?.status === "sent";
  if (!sent && o.replies.length === 0) return null;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          Replies
          {o.replies.length > 0 && <Badge variant="secondary">{o.replies.length}</Badge>}
        </CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        <PasteForm o={o} demo={people} />
        {o.replies.length > 0 && (
          <ul className="flex flex-col gap-2">
            {o.replies.map((r) => (
              <ReplyItem key={r.id} r={r} o={o} reading={reading} />
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
