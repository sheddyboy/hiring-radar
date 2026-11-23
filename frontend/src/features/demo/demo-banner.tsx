// Shown when the API runs in demo replay mode (DEMO_MODE=replay on the API).
export function DemoBanner({ on }: { on: boolean }) {
  if (!on) return null;
  return (
    <div
      role="status"
      className="border-b bg-sky-50 px-6 py-1.5 text-center text-xs text-sky-900 dark:bg-sky-950/40 dark:text-sky-200"
    >
      Demo mode: fictional companies, and runs replay recorded results. Nothing is charged
      and no real site is contacted.
    </div>
  );
}
