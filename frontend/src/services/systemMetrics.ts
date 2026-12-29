import type { ServiceMetrics } from "../types";

// The numbers of all services, put together so that every call is counted once.
//
// A call to the records or the LLM service is counted twice in the raw numbers: by the service that asked
// ("records") and by the one that answered ("records (served)"). The page counts it where it was answered. The
// asker's numbers are used only to notice that a service cannot be reached.

const SERVED = " (served)";
const INTERNAL = new Set(["records", "llm"]);
const ENOUGH = 5; // calls before a failure rate means something
const POOR = 0.2; // failing this often is a problem

export const SERVICE_TEXT: Record<string, { name: string; job: string; without: string }> = {
  orchestrator: { name: "Orchestrator", job: "Logins, and passing requests on", without: "nothing works" },
  retriever: { name: "Retriever", job: "Chats and document search", without: "chat and Study do not work" },
  llm: { name: "LLM service", job: "Asks the AI model", without: "the AI cannot answer" },
  records: { name: "Records", job: "Journal, trackers and flashcards", without: "nothing can be read or saved there" },
  ingestion: { name: "Ingestion worker", job: "Reads uploaded documents", without: "new uploads stay in processing" },
};

const PROVIDER_TEXT: Record<string, { name: string; job: string }> = {
  groq: { name: "Groq", job: "AI answers" },
  gemini: { name: "Gemini", job: "Search vectors" },
  cohere: { name: "Cohere", job: "Ranking of search results" },
  tavily: { name: "Tavily", job: "Web search" },
  exa: { name: "Exa", job: "Web search" },
  wikipedia: { name: "Wikipedia", job: "Web search" },
  duckduckgo: { name: "DuckDuckGo", job: "Web search" },
  email: { name: "Email", job: "Account mails" },
  pwned: { name: "Have I Been Pwned", job: "Leaked-password check" },
  redis: { name: "Redis", job: "Checked logins, rate limits, live updates and help answers" },
};

export const OUTCOME_TEXT: Record<string, string> = {
  ok: "worked", rate_limit: "over the provider's limit", client: "rejected", timeout: "timed out", connection: "no connection",
  server: "server error", other: "other error", refused: "stopped by our safety switch", busy: "too many at once", cancelled: "cancelled",
};

type Provider = ServiceMetrics["providers"][string];
type Breaker = Provider["breaker"]["state"];

export interface Calls {
  calls: number;
  failed: number;
  failedShare: number; // of the calls that were not cancelled, 0 to 1
  average: number | null; // seconds
  usual: number | null; // 95 of 100 calls took at most this long, in seconds
  running: number;
  outcomes: [string, number][]; // the failures by reason, most frequent first
}

export interface ServiceRow extends Calls {
  id: string;
  status: "up" | "down" | "refused";
  uptime: number | null; // seconds
  counted: boolean; // it counts the calls it receives
}

export interface OutsideRow extends Calls {
  id: string;
  name: string;
  job: string;
  state: Breaker;
  retryIn: number;
}

export interface TokenRow {
  step: string;
  model: string;
  calls: number;
  tokens: number;
}

export interface OperationRow extends Calls {
  service: string;
  provider: string;
  operation: string;
}

export interface CacheRow {
  service: string;
  name: string;
  hits: number;
  misses: number;
}

export interface SystemView {
  services: ServiceRow[];
  outside: OutsideRow[];
  tokens: TokenRow[];
  operations: OperationRow[];
  caches: CacheRow[];
  problems: string[];
}

export interface ServiceAnswer {
  id: string;
  status: "up" | "down" | "refused";
  metrics: ServiceMetrics | null;
}

// "chat_first_chunk" times the first piece of a call that is counted under "chat" already
const isPart = (operation: string) => operation.endsWith("_first_chunk");

// Between our own services "rejected" is an ordinary answer ("this list has no budget"), not a failure
const NOT_FAILED = new Set(["ok", "cancelled"]);
const NOT_FAILED_INSIDE = new Set([...NOT_FAILED, "client"]);
const isInside = (provider: string) => INTERNAL.has(provider) || provider.endsWith(SERVED);

function add(operations: Provider["ops"][string][], bounds: number[], inside: boolean, running = 0): Calls {
  const fine = inside ? NOT_FAILED_INSIDE : NOT_FAILED;
  const outcomes = new Map<string, number>();
  const buckets: number[] = [];
  let calls = 0, seconds = 0, worst = 0;

  for (const one of operations) {
    calls += one.calls;
    seconds += one.total_seconds;
    worst = Math.max(worst, one.max_seconds);
    one.buckets.forEach((count, index) => (buckets[index] = (buckets[index] ?? 0) + count));
    for (const [kind, count] of Object.entries(one.outcomes)) outcomes.set(kind, (outcomes.get(kind) ?? 0) + count);
  }

  const failures = [...outcomes].filter(([kind]) => !fine.has(kind)).sort((a, b) => b[1] - a[1]);
  const failed = failures.reduce((sum, [, count]) => sum + count, 0);
  const finished = calls - (outcomes.get("cancelled") ?? 0);
  let seen = 0;
  const slot = buckets.findIndex((count) => (seen += count) >= 0.95 * calls);

  return {
    calls, failed, failedShare: finished > 0 ? failed / finished : 0,
    average: calls ? seconds / calls : null,
    usual: calls ? Math.min(bounds[slot] ?? worst, worst) : null,
    running, outcomes: failures,
  };
}

const whole = (provider: Provider) => Object.entries(provider.ops).filter(([name]) => !isPart(name)).map(([, stats]) => stats);
const WORST: Breaker[] = ["closed", "half_open", "open"];

export function systemView(answers: ServiceAnswer[]): SystemView {
  const up = answers.flatMap(({ id, metrics }) => (metrics ? [{ id, metrics }] : []));
  const bounds = up[0]?.metrics.bucket_bounds ?? [];

  const services = answers.map(({ id, status, metrics }): ServiceRow => {
    const served = Object.entries(metrics?.providers ?? {}).filter(([name]) => name.endsWith(SERVED)).map(([, provider]) => provider);

    return {
      id, status, uptime: metrics?.uptime_seconds ?? null, counted: served.length > 0,
      ...add(served.flatMap(whole), bounds, true, served.reduce((sum, provider) => sum + provider.in_flight, 0)),
    };
  });

  // Every provider as the services that call it see it
  const callers = new Map<string, Provider[]>();

  for (const { metrics } of up) {
    for (const [name, provider] of Object.entries(metrics.providers)) {
      if (!name.endsWith(SERVED)) callers.set(name, [...(callers.get(name) ?? []), provider]);
    }
  }

  const rows = [...callers].map(([id, found]): OutsideRow => ({
    id, name: PROVIDER_TEXT[id]?.name ?? SERVICE_TEXT[id]?.name ?? id, job: PROVIDER_TEXT[id]?.job ?? "",
    state: found.map((one) => one.breaker.state).sort((a, b) => WORST.indexOf(b) - WORST.indexOf(a))[0],
    retryIn: Math.max(...found.map((one) => one.breaker.retry_in_seconds)),
    ...add(found.flatMap(whole), bounds, isInside(id), found.reduce((sum, one) => sum + one.in_flight, 0)),
  }));

  const tokens = new Map<string, TokenRow>();

  for (const row of up.flatMap(({ metrics }) => metrics.tokens)) {
    const key = row.step + "\n" + row.model;
    const before = tokens.get(key) ?? { step: row.step, model: row.model, calls: 0, tokens: 0 };

    tokens.set(key, { ...before, calls: before.calls + row.calls, tokens: before.tokens + row.prompt + row.completion });
  }

  return {
    services,
    outside: rows.filter((row) => !INTERNAL.has(row.id)).sort((a, b) => b.calls - a.calls || a.name.localeCompare(b.name)),
    tokens: [...tokens.values()].sort((a, b) => b.tokens - a.tokens),
    operations: up.flatMap(({ id, metrics }) => Object.entries(metrics.providers).flatMap(([provider, one]) =>
      Object.entries(one.ops).map(([operation, stats]) => ({ service: id, provider, operation, ...add([stats], bounds, isInside(provider)) })))),
    caches: up.flatMap(({ id, metrics }) => Object.entries(metrics.caches).map(([name, one]) => ({ service: id, name, hits: one.hits, misses: one.misses }))),
    problems: problemsOf(services, rows),
  };
}

function problemsOf(services: ServiceRow[], providers: OutsideRow[]): string[] {
  const found: string[] = [];

  for (const { id, status } of services) {
    const text = SERVICE_TEXT[id] ?? { name: id, without: "" };

    if (status === "down") found.push(`${text.name} gives no numbers. If it is not running, ${text.without}.`);
    if (status === "refused") found.push(`${text.name} refused the metrics token: METRICS_TOKEN must be the same in its .env and the orchestrator's.`);
  }

  for (const row of providers) {
    if (row.state === "open") found.push(`${row.name} is not answering, so calls to it are stopped. Next try in ${Math.ceil(row.retryIn)} seconds.`);
    else if (row.state === "half_open") found.push(`${row.name} was not answering and is being tried again now.`);
    else if (row.calls >= ENOUGH && row.failedShare >= POOR) {
      found.push(`${percentText(row.failedShare)} of the calls to ${row.name} failed, mostly: ${OUTCOME_TEXT[row.outcomes[0][0]] ?? row.outcomes[0][0]}.`);
    }
  }

  return found;
}

// ---------- Activity while the page is open ----------

export interface Sample {
  at: number; // milliseconds
  services: Record<string, { calls: number; failed: number }>; // calls to outside services, by the service that made them
}

export interface Slice {
  from: number;
  calls: number;
  failed: number;
}

export function sampleOf(answers: ServiceAnswer[], at: number): Sample {
  const services: Sample["services"] = {};

  for (const { id, metrics } of answers) {
    if (!metrics) continue;

    const outside = Object.entries(metrics.providers).filter(([name]) => !name.endsWith(SERVED) && !INTERNAL.has(name));
    const { calls, failed } = add(outside.flatMap(([, provider]) => whole(provider)), metrics.bucket_bounds, false);

    services[id] = { calls, failed };
  }

  return { at, services };
}

// New calls in each slice of time, from the change between two looks. A service that was restarted, or was away for a
// look, starts again from what it says next, so it never adds a false peak.
export function slicesOf(samples: Sample[], now: number, length: number, count: number): Slice[] {
  const end = Math.ceil(now / length) * length;
  const slices = Array.from({ length: count }, (_, index) => ({ from: end - (count - index) * length, calls: 0, failed: 0 }));

  for (let i = 1; i < samples.length; i += 1) {
    const slice = slices.find((one) => one.from <= samples[i].at && samples[i].at < one.from + length);

    if (!slice) continue;

    for (const [id, after] of Object.entries(samples[i].services)) {
      const before = samples[i - 1].services[id];

      if (!before || after.calls < before.calls) continue;
      slice.calls += after.calls - before.calls;
      slice.failed += Math.max(0, after.failed - before.failed);
    }
  }

  return slices;
}

// ---------- Words ----------

export function percentText(share: number): string {
  const percent = 100 * share;

  return percent > 0 && percent < 1 ? "under 1%" : Math.round(percent) + "%";
}

export function secondsText(seconds: number | null): string {
  if (seconds === null) return "–";
  if (seconds < 1) return Math.max(1, Math.round(seconds * 1000)) + " ms";

  return (seconds < 10 ? seconds.toFixed(1) : String(Math.round(seconds))) + " s";
}

export function uptimeText(seconds: number): string {
  const minutes = Math.floor(seconds / 60);

  if (minutes < 1) return "less than a minute";
  if (minutes < 60) return `${minutes} min`;
  if (minutes < 60 * 24) return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;

  return `${Math.floor(minutes / 1440)} d ${Math.floor((minutes % 1440) / 60)} h`;
}
