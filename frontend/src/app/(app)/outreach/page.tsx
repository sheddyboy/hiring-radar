"use client";

import { useState } from "react";

import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useQueue, type QueueStatus } from "@/features/outreach/api";
import { QueueList } from "@/features/outreach/queue-list";
import { useMe } from "@/lib/auth";

const EMPTY: Record<QueueStatus, string> = {
  pending: "Nothing is waiting for approval. Submit a draft from an opportunity.",
  sent: "Nothing sent yet.",
  rejected: "Nothing has been sent back.",
  approved: "No approved email is waiting to send.",
};

// Every outreach email across the workspace by stage. Approving sends at once,
// and only ever to the local sandbox inbox. Demo workspace only.
export default function OutreachPage() {
  const me = useMe(true);
  const allowed = me.data?.people_features ?? false;
  const [tab, setTab] = useState<QueueStatus>("pending");
  const queue = useQueue(tab, allowed);

  if (me.isPending) return <p className="text-muted-foreground">Loading…</p>;
  if (!allowed) {
    return (
      <p className="text-muted-foreground">Outreach is only available in the demo workspace.</p>
    );
  }
  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-semibold">Outreach</h1>
      <p className="text-sm text-muted-foreground">
        Emails written from opportunities. Nothing leaves without approval, and approved emails go
        only to the local sandbox inbox, at fictional addresses.
      </p>
      <Tabs value={tab} onValueChange={(value) => setTab(value as QueueStatus)}>
        <TabsList>
          <TabsTrigger value="pending">Waiting for approval</TabsTrigger>
          <TabsTrigger value="sent">Sent</TabsTrigger>
          <TabsTrigger value="rejected">Sent back</TabsTrigger>
          <TabsTrigger value="approved">Send failed</TabsTrigger>
        </TabsList>
      </Tabs>
      {queue.isPending && <p className="text-muted-foreground">Loading…</p>}
      {queue.error && <p className="text-destructive">{queue.error.message}</p>}
      {queue.data?.length === 0 && <p className="text-muted-foreground">{EMPTY[tab]}</p>}
      {queue.data && queue.data.length > 0 && <QueueList items={queue.data} />}
    </div>
  );
}
