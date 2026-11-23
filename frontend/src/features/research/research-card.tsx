"use client";

import type { ReactNode } from "react";

import { timeAgo } from "@/features/activity/format";
import { useCompanyResearch, type Research } from "@/features/research/api";
import { leadershipLine, noteDate } from "@/features/research/format";
import { dollars } from "@/features/spend/format";
import { ExternalLink, safeHref } from "@/lib/links";

type Item = { key: string; text: string; date?: string | null; url: string };

function Source({ url }: { url: string }) {
  const href = safeHref(url);
  return href ? (
    <span className="text-xs">
      <ExternalLink href={href}>source</ExternalLink>
    </span>
  ) : null;
}

function Section({ title, items }: { title: string; items: Item[] }) {
  if (items.length === 0) return null;
  return (
    <div className="flex flex-col gap-1">
      <h4 className="text-xs font-medium text-muted-foreground">{title}</h4>
      <ul className="flex flex-col gap-1">
        {items.map((item) => (
          <li key={item.key} className="flex flex-wrap items-baseline gap-x-2 text-sm">
            {noteDate(item.date) && (
              <span className="text-xs tabular-nums text-muted-foreground">
                {noteDate(item.date)}
              </span>
            )}
            <span>{item.text}</span>
            <Source url={item.url} />
          </li>
        ))}
      </ul>
    </div>
  );
}

function Block({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <h4 className="text-xs font-medium text-muted-foreground">{title}</h4>
      <div className="text-sm">{children}</div>
    </div>
  );
}

function Note({ note }: { note: Research }) {
  const n = note.notes;
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm">{n.overview}</p>
      {n.ownership && <Block title="Ownership">{n.ownership}</Block>}
      {n.bd_angle && <Block title="Why they may need senior hires">{n.bd_angle}</Block>}
      <Section
        title="Funding"
        items={(n.funding ?? []).map((f, i) => ({
          key: `f${i}`,
          text: f.amount ? `${f.round}, ${f.amount}` : f.round,
          date: f.date,
          url: f.url,
        }))}
      />
      <Section
        title="Recent developments"
        items={(n.recent_developments ?? []).map((d, i) => ({
          key: `d${i}`,
          text: d.summary,
          date: d.date,
          url: d.url,
        }))}
      />
      <Section
        title="Leadership changes"
        items={(n.leadership_changes ?? []).map((c, i) => ({
          key: `l${i}`,
          text: leadershipLine(c),
          date: c.date,
          url: c.url,
        }))}
      />
      <Section
        title="Hiring signals"
        items={(n.hiring_signals ?? []).map((h, i) => ({
          key: `h${i}`,
          text: h.summary,
          date: h.date,
          url: h.url,
        }))}
      />
      {(n.open_questions ?? []).length > 0 && (
        <Block title="Open questions">
          <ul className="list-disc pl-4">
            {(n.open_questions ?? []).map((q) => (
              <li key={q}>{q}</li>
            ))}
          </ul>
        </Block>
      )}
      {note.sources.length > 0 && (
        <details className="text-xs text-muted-foreground">
          <summary className="cursor-pointer">
            {note.sources.length} {note.sources.length === 1 ? "source" : "sources"} Exa cited
          </summary>
          <ul className="mt-1 flex flex-col gap-0.5">
            {note.sources.map((s) => {
              const href = safeHref(s.url);
              return (
                <li key={s.url}>
                  {href ? <ExternalLink href={href}>{s.title || s.url}</ExternalLink> : s.url}
                </li>
              );
            })}
          </ul>
        </details>
      )}
      <p className="text-xs text-muted-foreground">
        {timeAgo(note.created_at)} · effort {note.effort} · {dollars(note.cost_dollars)}
        {note.cost_source === "estimate" ? " (our estimate)" : ""}
      </p>
    </div>
  );
}

// Research notes from Exa's agent: sourced, but not checked facts, so they
// never change the company's details above.
export function ResearchCard({ companyId, fromProject }: { companyId: string; fromProject: boolean }) {
  const research = useCompanyResearch(companyId);
  if (research.isPending) return <p className="text-sm text-muted-foreground">Loading research…</p>;
  if (research.error) return <p className="text-sm text-destructive">{research.error.message}</p>;
  const [latest, ...older] = research.data;

  return (
    <div className="flex flex-col gap-4">
      <p className="text-xs text-muted-foreground">
        Notes from Exa&apos;s research agent, each with the page it came from. They are not checked
        facts and never change the company details.
      </p>
      {!latest ? (
        <p className="text-sm text-muted-foreground">
          {fromProject
            ? "No research yet. Research this company to get sourced notes."
            : "No research yet. Open this company from a project to research it."}
        </p>
      ) : (
        <Note note={latest} />
      )}
      {older.map((note) => (
        <details key={note.id} className="border-t pt-2">
          <summary className="cursor-pointer text-sm text-muted-foreground">
            Earlier research, {timeAgo(note.created_at)}
          </summary>
          <div className="mt-2">
            <Note note={note} />
          </div>
        </details>
      ))}
    </div>
  );
}
