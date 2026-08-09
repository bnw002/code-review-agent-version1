import { getAuthToken } from "../api/client";

export type ReviewSocketEvent =
  | { event: "progress"; stage: string; completed: number; total: number }
  | { event: "engine_failed"; engine_id: string }
  | { event: "completed"; status: string; findings_count: number };

/** Every status `ReviewOrchestrator.run_review` can leave a review in
 * that won't change again (`app/core/entities/review.py::ReviewStatus`
 * minus `queued`/`running`) — shared by the poll fallback below (to
 * decide when to stop treating updates as "still in progress") and by
 * `ReviewProgress.tsx` (to decide when to stop watching this review). */
export const TERMINAL_REVIEW_STATUSES = new Set([
  "completed",
  "failed",
  "partial_timeout",
  "partial_budget_exceeded",
]);

const POLL_INTERVAL_MS = 3000;

/**
 * Live review-progress relay (SPEC §6.4/§15.4/§17.7). Falls back to
 * polling `GET /api/v1/reviews/{id}` if the WebSocket drops for any
 * reason other than the two documented terminal close codes (`4401`
 * auth failure, `4404` not found) — those are surfaced as errors, not
 * retried past, since polling the same endpoint would fail identically.
 */
export function subscribeToReview(
  reviewId: string,
  onUpdate: (update: ReviewSocketEvent) => void,
  onTerminalError?: (code: number) => void,
): () => void {
  const token = getAuthToken() ?? "";
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(
    `${protocol}//${window.location.host}/ws/reviews/${reviewId}?token=${encodeURIComponent(token)}`,
  );
  // Deliberately the concrete DOM type (`number`), not `ReturnType<typeof
  // window.setInterval>`: that derivation is fragile whenever @types/node
  // is visible anywhere in the same compilation (as it now is, via
  // reviewSocket.test.ts importing this module into the vitest project) —
  // `window`'s type is `Window & typeof globalThis`, so Node's competing
  // `setInterval` overload merges in; `ReturnType<>` on an overloaded
  // signature resolves to the *last* overload (Node's `Timeout`) while
  // the actual call below resolves via normal overload matching (DOM's
  // `number`) — two different answers for what should be one type. This
  // is the same class of bug Iteration 2 already hit once for this exact
  // line; pinning the annotation to the real DOM type removes the
  // fragility instead of chasing which tsconfig leaks Node globals next.
  let pollHandle: number | undefined;
  let stopped = false;

  ws.onmessage = (event: MessageEvent<string>) => {
    onUpdate(JSON.parse(event.data) as ReviewSocketEvent);
  };

  ws.onclose = (event: CloseEvent) => {
    if (stopped) return;
    if (event.code === 4401 || event.code === 4404) {
      onTerminalError?.(event.code);
      return;
    }
    pollHandle = window.setInterval(() => void pollOnce(), POLL_INTERVAL_MS);
  };

  async function pollOnce(): Promise<void> {
    const response = await fetch(`/api/v1/reviews/${reviewId}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!response.ok) return;
    const data = (await response.json()) as {
      status: string;
      progress: { stage: string; completed_engines: number; total_engines: number };
      findings_count: number;
    };
    onUpdate(
      TERMINAL_REVIEW_STATUSES.has(data.status)
        ? { event: "completed", status: data.status, findings_count: data.findings_count }
        : {
            event: "progress",
            stage: data.progress.stage,
            completed: data.progress.completed_engines,
            total: data.progress.total_engines,
          },
    );
  }

  return () => {
    stopped = true;
    ws.close();
    if (pollHandle !== undefined) window.clearInterval(pollHandle);
  };
}