"use client";

import { useState } from "react";

import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useTasks, type TaskStatus } from "@/features/tasks/api";
import { TaskList } from "@/features/tasks/task-list";
import { useMe } from "@/lib/auth";

const EMPTY: Record<TaskStatus, string> = {
  open: "No follow-ups to do. They are scheduled when a first email is sent.",
  done: "Nothing done yet.",
  skipped: "Nothing skipped.",
  stopped: "No follow-ups have been stopped.",
};

// Follow-ups and calls across the workspace. Open ones by due date; stopped
// ones say why. Demo workspace only.
export default function TasksPage() {
  const me = useMe(true);
  const allowed = me.data?.people_features ?? false;
  const [tab, setTab] = useState<TaskStatus>("open");
  const tasks = useTasks(tab, allowed);

  if (me.isPending) return <p className="text-muted-foreground">Loading…</p>;
  if (!allowed) {
    return <p className="text-muted-foreground">Tasks are only available in the demo workspace.</p>;
  }
  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-semibold">Tasks</h1>
      <p className="text-sm text-muted-foreground">
        Two follow-ups after every first email, at 3 and 7 working days, plus any calls you add.
        They stop by themselves on a reply, an unsubscribe, an exclusion, the role or opportunity
        closing, or three emails to a company in 30 days.
      </p>
      <Tabs value={tab} onValueChange={(value) => setTab(value as TaskStatus)}>
        <TabsList>
          <TabsTrigger value="open">To do</TabsTrigger>
          <TabsTrigger value="done">Done</TabsTrigger>
          <TabsTrigger value="skipped">Skipped</TabsTrigger>
          <TabsTrigger value="stopped">Stopped</TabsTrigger>
        </TabsList>
      </Tabs>
      {tasks.isPending && <p className="text-muted-foreground">Loading…</p>}
      {tasks.error && <p className="text-destructive">{tasks.error.message}</p>}
      {tasks.data?.length === 0 && <p className="text-muted-foreground">{EMPTY[tab]}</p>}
      {tasks.data && tasks.data.length > 0 && <TaskList items={tasks.data} />}
    </div>
  );
}
