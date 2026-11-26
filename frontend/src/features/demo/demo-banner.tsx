// Shown when the API runs in demo replay mode (DEMO_MODE=replay on the API).
// With DEMO_LIVE_LLM on, the AI steps call OpenAI for real, so it says so.
export function DemoBanner({ on, liveAi }: { on: boolean; liveAi: boolean }) {
  if (!on) return null;
  return (
    <div
      role="status"
      className="border-b bg-sky-50 px-6 py-1.5 text-center text-xs text-sky-900 dark:bg-sky-950/40 dark:text-sky-200"
    >
      {liveAi
        ? "Demo mode: fictional companies and people. AI steps run live on this fictional data; everything else replays recorded results, and no real site is contacted."
        : "Demo mode: fictional companies, and runs replay recorded results. Nothing is charged and no real site is contacted."}
    </div>
  );
}
