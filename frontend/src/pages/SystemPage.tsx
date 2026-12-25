import type { ReactNode } from "react";
import { PageHead } from "../components/PageHead";
import { WorkspaceShell } from "../components/WorkspaceShell";
import {
  OUTCOME_TEXT, SERVICE_TEXT, percentText, secondsText, slicesOf, systemView, uptimeText,
  type Calls, type OutsideRow, type ServiceRow, type Slice,
} from "../services/systemMetrics";
import { useSystemMetrics } from "./useSystemMetrics";

const SLICE_MS = 30_000;
const SLICES = 20;

const number = (value: number) => value.toLocaleString();
const callsText = (count: number) => `${number(count)} ${count === 1 ? "call" : "calls"}`;
const reasons = (row: Calls) => row.outcomes.map(([kind, count]) => `${number(count)} ${OUTCOME_TEXT[kind] ?? kind}`).join(", ");
const clock = (at: number) => new Date(at).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });

// A state is always said in words beside its colour
const State = ({ kind, children }: { kind: "good" | "bad" | "warn" | "idle"; children: ReactNode }) => (
  <span className={"system-state is-" + kind}><i aria-hidden="true" />{children}</span>
);

function ServiceCard({ row }: { row: ServiceRow }) {
  const text = SERVICE_TEXT[row.id] ?? { name: row.id, job: "" };

  return (
    <li>
      <State kind={row.status === "up" ? "good" : row.status === "down" ? "bad" : "warn"}>
        {row.status === "up" ? "Running" : row.status === "down" ? "No answer" : "Token refused"}
      </State>
      <strong>{text.name}</strong>
      <span>{text.job}</span>
      {row.uptime !== null && <small>Up for {uptimeText(row.uptime)}</small>}
      {row.counted && row.calls > 0 && (
        <small>{callsText(row.calls)} answered, {row.failed ? `${number(row.failed)} failed` : "none failed"}, {secondsText(row.average)} on average</small>
      )}
    </li>
  );
}

const outsideState = (row: OutsideRow) =>
  row.state === "open" ? <State kind="bad">Not answering</State>
    : row.state === "half_open" ? <State kind="warn">Being tested</State>
      : row.calls === 0 ? <State kind="idle">Not used yet</State>
        : row.failed === row.calls ? <State kind="bad">Failing</State>
          : <State kind="good">Working</State>;

function Activity({ slices }: { slices: Slice[] }) {
  const most = Math.max(...slices.map((slice) => slice.calls), 1);
  const calls = slices.reduce((sum, slice) => sum + slice.calls, 0);
  const failed = slices.reduce((sum, slice) => sum + slice.failed, 0);

  return (
    <>
      <p className="system-quiet">
        {calls ? `${callsText(calls)} in the last 10 minutes, ${failed ? `${number(failed)} failed` : "none failed"}.` : "No calls yet. Send a chat message and it shows up here."}
        {" "}Counted only while this page is open.
      </p>
      {calls > 0 && (
        <>
          <ol className="system-bars" aria-label="Calls to outside services, every 30 seconds">
            {slices.map((slice) => {
              const spoken = `${clock(slice.from)}: ${callsText(slice.calls)}${slice.failed ? `, ${number(slice.failed)} failed` : ""}`;

              return (
                <li key={slice.from} title={spoken} aria-label={spoken}>
                  {slice.failed > 0 && <i className="is-failed" style={{ height: (100 * slice.failed) / most + "%" }} />}
                  {slice.calls > slice.failed && <i style={{ height: (100 * (slice.calls - slice.failed)) / most + "%" }} />}
                </li>
              );
            })}
          </ol>
          <p className="system-ends" aria-hidden="true"><span>{clock(slices[0].from)}</span><span>most in 30 s: {number(most)}</span><span>now</span></p>
        </>
      )}
    </>
  );
}

function Table({ label, head, rows }: { label: string; head: string[]; rows: { key: string; cells: ReactNode[] }[] }) {
  return (
    <div className="system-scroll" tabIndex={0} role="group" aria-label={label}>
      <table>
        <thead><tr>{head.map((cell) => <th key={cell} scope="col">{cell}</th>)}</tr></thead>
        <tbody>
          {rows.map(({ key, cells: [first, ...rest] }) => (
            <tr key={key}><th scope="row">{first}</th>{rest.map((cell, index) => <td key={index} data-label={head[index + 1]}>{cell}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// Every service's numbers on one page, for an administrator: what is running, what the outside services do, and
// what the AI costs. Counts and times only; nothing anyone wrote.
export function SystemPage({ onLogout, displayName = "" }: { onLogout: () => void; displayName?: string }) {
  const { answers, samples, at, status } = useSystemMetrics(onLogout);
  const view = answers && systemView(answers);
  const tokens = view?.tokens.reduce((sum, row) => sum + row.tokens, 0) ?? 0;

  return (
    <WorkspaceShell current="system" title="System" displayName={displayName} onLogout={onLogout}>
      <main className="library-page system-page">
        <div className="system-inner">
          <PageHead title="System" text="Every service on one page. Counts and times only: nothing anyone wrote is shown here." />

          {status === "denied" && <p className="error-message" role="alert">This page is for administrators.</p>}
          {status === "loading" && <p className="system-quiet" role="status">Asking every service…</p>}
          {status === "lost" && (
            <p className="error-message" role="alert">
              Could not reach the server{at ? `, so these are the numbers from ${clock(at)}` : ""}. Trying again every few seconds.
            </p>
          )}

          {view && status !== "denied" && (
            <>
              <section className={"system-banner" + (view.problems.length ? " is-bad" : "")} aria-label="Overall">
                <h2>{view.problems.length === 0 ? "✓ Everything is working" : view.problems.length === 1 ? "! 1 thing needs a look" : `! ${view.problems.length} things need a look`}</h2>
                {view.problems.length > 0 && <ul>{view.problems.map((line) => <li key={line}>{line}</li>)}</ul>}
              </section>

              <section aria-labelledby="system-services">
                <h2 id="system-services">Our services</h2>
                <ul className="system-services">{view.services.map((row) => <ServiceCard key={row.id} row={row} />)}</ul>
              </section>

              <section className="system-card" aria-labelledby="system-outside">
                <h2 id="system-outside">Outside services</h2>
                {view.outside.length === 0 ? (
                  <p className="system-quiet">None used since the start. Groq, Gemini and the others appear here after their first call.</p>
                ) : (
                  <Table
                    label="Outside services" head={["Service", "Now", "Calls", "Failed", "Average", "95 of 100 within"]}
                    rows={view.outside.map((row) => ({
                      key: row.id,
                      cells: [
                        <>{row.name}{row.job && <small>{row.job}</small>}</>, outsideState(row), number(row.calls),
                        row.failed ? <>{number(row.failed)} ({percentText(row.failedShare)})<small>{reasons(row)}</small></> : "none",
                        secondsText(row.average), secondsText(row.usual),
                      ],
                    }))}
                  />
                )}
              </section>

              <div className="system-pair">
                <section className="system-card" aria-labelledby="system-activity">
                  <h2 id="system-activity">Activity</h2>
                  <Activity slices={slicesOf(samples, at, SLICE_MS, SLICES)} />
                </section>

                <section className="system-card" aria-labelledby="system-tokens">
                  <h2 id="system-tokens">AI use</h2>
                  {tokens === 0 ? <p className="system-quiet">The AI has not been used since the start.</p> : (
                    <>
                      <p className="system-quiet">{number(tokens)} tokens since the start. Your AI limits are counted in tokens.</p>
                      <ul className="system-tokens">
                        {view.tokens.map((row) => (
                          <li key={row.step + row.model}>
                            <strong>{row.step}</strong><span>{number(row.tokens)} ({percentText(row.tokens / tokens)})</span>
                            <span className="system-share" aria-hidden="true"><i style={{ width: (100 * row.tokens) / view.tokens[0].tokens + "%" }} /></span>
                            <small>{callsText(row.calls)} to {row.model}</small>
                          </li>
                        ))}
                      </ul>
                    </>
                  )}
                </section>
              </div>

              <details className="system-card">
                <summary>All the details</summary>
                <h3>Every kind of call</h3>
                <p className="system-quiet">
                  A call between two of our services appears twice here: at the one that asked and, marked “served”, at the one that answered.
                </p>
                <Table
                  label="Every kind of call" head={["Call", "Counted by", "Calls", "Failed", "Average", "95 of 100 within"]}
                  rows={view.operations.map((row) => ({
                    key: [row.service, row.provider, row.operation].join(),
                    cells: [
                      <>{row.operation.replace(/_first_chunk$/, ", first words")}<small>{row.provider}</small></>, SERVICE_TEXT[row.service]?.name ?? row.service,
                      number(row.calls), row.failed ? <>{number(row.failed)}<small>{reasons(row)}</small></> : "none", secondsText(row.average), secondsText(row.usual),
                    ],
                  }))}
                />
                {view.caches.length > 0 && (
                  <>
                    <h3>Answers kept to save calls</h3>
                    <Table
                      label="Caches" head={["Kept", "In", "Used again", "Had to be fetched"]}
                      rows={view.caches.map((row) => ({ key: row.service + row.name, cells: [row.name, SERVICE_TEXT[row.service]?.name ?? row.service, number(row.hits), number(row.misses)] }))}
                    />
                  </>
                )}
              </details>

              <p className="system-quiet">Updated at {new Date(at).toLocaleTimeString()}, every 5 seconds. The counts start again when a service is restarted.</p>
            </>
          )}
        </div>
      </main>
    </WorkspaceShell>
  );
}
