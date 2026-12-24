import { describe, expect, it } from "vitest";
import type { ServiceMetrics } from "../types";
import { sampleOf, secondsText, slicesOf, systemView, uptimeText, type ServiceAnswer } from "./systemMetrics";

type Provider = ServiceMetrics["providers"][string];

const op = (outcomes: Record<string, number>, each = 0.2, buckets?: number[]) => {
  const calls = Object.values(outcomes).reduce((sum, count) => sum + count, 0);
  return { calls, outcomes, total_seconds: calls * each, max_seconds: each, buckets: buckets ?? [0, calls, 0, 0] };
};
const provider = (ops: Provider["ops"], state: "closed" | "open" | "half_open" = "closed", retry = 0): Provider => ({
  limit: 8, in_flight: 1, breaker: { state, failures: 0, retry_in_seconds: retry }, ops,
});
const up = (id: string, providers: ServiceMetrics["providers"], more: Partial<ServiceMetrics> = {}): ServiceAnswer => ({
  id, status: "up", metrics: { service: id, uptime_seconds: 60, bucket_bounds: [0.1, 0.25, 1], providers, caches: {}, tokens: [], ...more },
});

describe("systemView", () => {
  it("counts a call between two services once, where it was answered", () => {
    const view = systemView([
      up("retriever", { records: provider({ ListRecords: op({ ok: 3 }) }) }), up("orchestrator", { records: provider({ ListRecords: op({ ok: 2 }) }) }),
      up("records", { "records (served)": provider({ ListRecords: op({ ok: 5 }) }) }),
    ]);

    expect(view.services.map((row) => [row.id, row.counted, row.calls])).toEqual([["retriever", false, 0], ["orchestrator", false, 0], ["records", true, 5]]);
    expect(view.outside).toEqual([]);
    expect(view.problems).toEqual([]);
  });

  it("adds an outside service up over all services that call it", () => {
    const [gemini] = systemView([
      up("retriever", { gemini: provider({ embed: op({ ok: 8, rate_limit: 1 }, 0.2) }) }), up("ingestion", { gemini: provider({ embed: op({ ok: 1 }, 0.6, [0, 0, 1, 0]) }) }),
    ]).outside;

    expect(gemini).toMatchObject({ name: "Gemini", calls: 10, failed: 1, failedShare: 0.1, running: 2, outcomes: [["rate_limit", 1]] });
    expect(gemini.average).toBeCloseTo(0.24);
    expect(gemini.usual).toBe(0.6); // the bound is 1 s, but no call took longer than 0.6
  });

  it("leaves out the first-words timing, which is the same call again, and does not count a cancelled call as failed", () => {
    const [groq] = systemView([up("llm", { groq: provider({ chat: op({ ok: 1, cancelled: 3 }), chat_first_chunk: op({ ok: 4 }) }) })]).outside;

    expect(groq).toMatchObject({ calls: 4, failed: 0 });
  });

  it("takes 'rejected' as an answer between our services, and as a failure outside", () => {
    const view = systemView([up("retriever", { records: provider({ GetBudgetStatus: op({ client: 9 }) }), cohere: provider({ rerank: op({ client: 9 }) }) })]);

    expect(view.problems).toEqual(["100% of the calls to Cohere failed, mostly: rejected."]);
  });

  it("names a service that is down, a wrong token and a provider that is stopped", () => {
    const view = systemView([
      { id: "ingestion", status: "down", metrics: null }, { id: "records", status: "refused", metrics: null },
      up("llm", { groq: provider({ chat: op({ timeout: 5 }) }, "open", 11.2) }),
    ]);

    expect(view.problems).toEqual([
      "Ingestion worker gives no numbers. If it is not running, new uploads stay in processing.",
      "Records refused the metrics token: METRICS_TOKEN must be the same in its .env and the orchestrator's.",
      "Groq is not answering, so calls to it are stopped. Next try in 12 seconds.",
    ]);
  });

  it("does not call a few failed calls a problem", () => {
    expect(systemView([up("llm", { groq: provider({ chat: op({ timeout: 2 }) }) })]).problems).toEqual([]);
  });

  it("adds tokens by step and model, the biggest first", () => {
    const row = (step: string, prompt: number) => ({ step, model: "m", calls: 1, prompt, completion: 10 });

    expect(systemView([up("llm", {}, { tokens: [row("title", 5), row("answer", 90)] }), up("ingestion", {}, { tokens: [row("answer", 90)] })]).tokens).toEqual([
      { step: "answer", model: "m", calls: 2, tokens: 200 }, { step: "title", model: "m", calls: 1, tokens: 15 },
    ]);
  });

  it("works when no service answers", () => {
    expect(systemView([{ id: "llm", status: "down", metrics: null }]).outside).toEqual([]);
  });
});

describe("the activity", () => {
  const look = (at: number, calls: number | null) =>
    sampleOf([calls === null ? { id: "llm", status: "down", metrics: null } : up("llm", { groq: provider({ chat: op({ ok: calls - 1, timeout: 1 }) }), records: provider({ x: op({ ok: 99 }) }) })], at);

  it("shows the new calls to outside services in each slice, never those from before the page was opened", () => {
    expect(slicesOf([look(1000, 50), look(11_000, 53), look(12_000, 54)], 12_000, 10_000, 2)).toEqual([
      { from: 0, calls: 0, failed: 0 }, { from: 10_000, calls: 4, failed: 0 },
    ]);
  });

  it("adds no false peak after a restart or a look that failed", () => {
    expect(slicesOf([look(1000, 50), look(2000, 2), look(3000, null), look(4000, 60)], 5000, 10_000, 1)).toEqual([{ from: 0, calls: 0, failed: 0 }]);
  });
});

describe("the words", () => {
  it("are short and readable", () => {
    expect([null, 0.0004, 0.24, 2.345, 31.4].map(secondsText)).toEqual(["–", "1 ms", "240 ms", "2.3 s", "31 s"]);
    expect([20, 500, 7500, 180_000].map(uptimeText)).toEqual(["less than a minute", "8 min", "2 h 5 min", "2 d 2 h"]);
  });
});
