import { getAuthToken } from "../api/client";

export type ReviewSocketEvent =
  | { event: "progress"; stage: string; completed: number; total: number }
  | { event: "engine_failed"; engine_id: string }
  | { event: "completed"; findings_count: number };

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
  let pollHandle: ReturnType<typeof window.setInterval> | undefined;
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
      data.status === "completed" || data.status === "failed"
        ? { event: "completed", findings_count: data.findings_count }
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