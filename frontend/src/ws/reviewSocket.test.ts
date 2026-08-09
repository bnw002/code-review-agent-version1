import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { subscribeToReview } from "./reviewSocket";

class FakeWebSocket {
  static instances: FakeWebSocket[] = [];
  onmessage: ((event: MessageEvent<string>) => void) | null = null;
  onclose: ((event: CloseEvent) => void) | null = null;

  constructor(public url: string) {
    FakeWebSocket.instances.push(this);
  }

  close(): void {
    /* no-op — nothing to assert on for the polling-fallback tests */
  }

  triggerClose(code: number): void {
    this.onclose?.({ code } as CloseEvent);
  }
}

describe("subscribeToReview polling fallback", () => {
  const originalWebSocket = globalThis.WebSocket;
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    FakeWebSocket.instances = [];
    globalThis.WebSocket = FakeWebSocket as unknown as typeof WebSocket;
    vi.useFakeTimers();
  });

  afterEach(() => {
    globalThis.WebSocket = originalWebSocket;
    globalThis.fetch = originalFetch;
    vi.useRealTimers();
  });

  it("reports 'progress' while running and 'completed' with the real status once a partial/terminal outcome appears — never looping forever on a non-completed/failed terminal status (OQ-3)", async () => {
    const updates: unknown[] = [];
    let call = 0;
    globalThis.fetch = vi.fn().mockImplementation(() => {
      call += 1;
      const body =
        call === 1
          ? {
              status: "running",
              progress: {
                stage: "security",
                completed_engines: 1,
                total_engines: 2,
              },
              findings_count: 0,
            }
          : {
              status: "partial_timeout",
              progress: {
                stage: "performance",
                completed_engines: 1,
                total_engines: 2,
              },
              findings_count: 1,
            };
      return Promise.resolve({ ok: true, json: () => Promise.resolve(body) });
    });

    const unsubscribe = subscribeToReview("rev-1", (update) =>
      updates.push(update),
    );
    const socket = FakeWebSocket.instances[0];
    socket.triggerClose(1006); // non-4401/4404 close -> starts the poll fallback

    await vi.advanceTimersByTimeAsync(3000);
    await vi.advanceTimersByTimeAsync(3000);
    unsubscribe();

    expect(updates).toEqual([
      { event: "progress", stage: "security", completed: 1, total: 2 },
      { event: "completed", status: "partial_timeout", findings_count: 1 },
    ]);
  });

  it("surfaces 4401/4404 as a terminal error instead of starting the poll fallback", () => {
    globalThis.fetch = vi.fn();
    const onTerminalError = vi.fn();

    const unsubscribe = subscribeToReview(
      "rev-1",
      () => {
        throw new Error("onUpdate should not be called for an auth failure");
      },
      onTerminalError,
    );
    FakeWebSocket.instances[0].triggerClose(4401);
    unsubscribe();

    expect(onTerminalError).toHaveBeenCalledWith(4401);
    expect(globalThis.fetch).not.toHaveBeenCalled();
  });
});