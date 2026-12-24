#!/usr/bin/env bash
# Runs the whole backend in one container: the records service, the retriever, the ingestion service,
# the ingestion worker and the orchestrator. Only the orchestrator is public.
# If any of them ends, the others are stopped and the container exits, so the
# host starts it again.

# Stop at once with one clear line, before four services each fail on it
# (common/database.py applies the same rule in every service)
if [ "${APP_ENV:-}" = "production" ] && [ -z "${DATABASE_URL// /}" ] \
    && [ "${ALLOW_SQLITE_IN_PRODUCTION:-}" != "true" ]; then
    echo "DATABASE_URL is required in production; SQLite data would be lost on restart." >&2
    exit 1
fi

if [ "${APP_ENV:-}" = "production" ] && [ -z "${RECORDS_DATABASE_URL// /}" ] \
    && [ "${ALLOW_SQLITE_IN_PRODUCTION:-}" != "true" ]; then
    echo "RECORDS_DATABASE_URL is required in production; SQLite data would be lost on restart." >&2
    exit 1
fi

# The services share these secrets only with each other, so new ones at every
# start are fine. A value that is already set is kept.
new_token() { python -c "import secrets; print(secrets.token_urlsafe(32))"; }
export CHAT_SERVICE_TOKEN="${CHAT_SERVICE_TOKEN:-$(new_token)}"
export INGEST_SERVICE_TOKEN="${INGEST_SERVICE_TOKEN:-$(new_token)}"
# Only the orchestrator calls records (the retriever's calls come through its relay). One container shares one
# environment, so the retriever process can see this token here; it has no code that uses it (tested), and a
# separate deployment of each service would keep it from the retriever.
export RECORDS_SERVICE_TOKEN="${RECORDS_SERVICE_TOKEN:-$(new_token)}"
export LLM_SERVICE_TOKEN="${LLM_SERVICE_TOKEN:-$(new_token)}"

# gRPC logs only real errors. Its info lines include a "Handshake failed ...
# HTTP_REQUEST" every second: Render probing the internal TLS ports with plain
# HTTP. Those probes are refused and harmless.
export GRPC_VERBOSITY=ERROR

# Each service starts its own metrics page on its own default port (retriever 9101, ingestion
# worker 9102, records 9103, llm 9104, orchestrator 9105). Do not set one METRICS_PORT for the whole container: they would collide.

# The services talk over this machine only
export CHAT_BIND_HOST=127.0.0.1
export CHAT_SERVICE_PORT=50051
export CHAT_SERVICE_ADDRESS=127.0.0.1:50051
export INGEST_BIND_HOST=127.0.0.1
export INGEST_PORT=8100
export INGEST_SERVICE_ADDRESS=127.0.0.1:8100
export RECORDS_BIND_HOST=127.0.0.1
export RECORDS_SERVICE_PORT=50052
export RECORDS_SERVICE_ADDRESS=127.0.0.1:50052
export LLM_BIND_HOST=127.0.0.1
export LLM_SERVICE_PORT=50053
export LLM_SERVICE_ADDRESS=127.0.0.1:50053

# TLS between the services. A new self-signed pair at every start, like the
# tokens above: it exists only inside this container, is never committed and
# is never reused. The services encrypt with it and the orchestrator checks
# it; the tokens still prove who is calling. A certificate that is already
# set (CHAT_TLS_CERT) is kept.
if [ -z "${CHAT_TLS_CERT:-}" ]; then
    tls_dir="$(mktemp -d)"
    if ! (cd "$tls_dir" && python /app/orchestrator/make_dev_certs.py > /dev/null); then
        echo "Could not create the TLS certificate" >&2
        exit 1
    fi
    chmod 600 "$tls_dir/certs/server.key"

    export CHAT_TLS_CERT="$tls_dir/certs/server.crt"
    export CHAT_TLS_KEY="$tls_dir/certs/server.key"
    export CHAT_TLS_CA="$CHAT_TLS_CERT"
    export INGEST_TLS_CERT="$CHAT_TLS_CERT"
    export INGEST_TLS_KEY="$CHAT_TLS_KEY"
    export INGEST_TLS_CA="$CHAT_TLS_CERT"
    export RECORDS_TLS_CERT="$CHAT_TLS_CERT"
    export RECORDS_TLS_KEY="$CHAT_TLS_KEY"
    export RECORDS_TLS_CA="$CHAT_TLS_CERT"
    export LLM_TLS_CERT="$CHAT_TLS_CERT"
    export LLM_TLS_KEY="$CHAT_TLS_KEY"
    export LLM_TLS_CA="$CHAT_TLS_CERT"
fi

pids=()

# The records service first: the retriever calls it for journals and trackers
(cd /app/records && exec python main.py) &
pids+=($!)

# The LLM service next: the only process that holds the model keys (GROQ_API_KEY and the others)
(cd /app/llm && exec python main.py) &
pids+=($!)

(cd /app/retriever && exec python main.py) &
pids+=($!)

(cd /app/ingestion && exec python main.py) &
pids+=($!)

(cd /app/ingestion && exec python worker.py) &
pids+=($!)

# Render says which port to use in $PORT
(cd /app/orchestrator && exec uvicorn main:app --host 0.0.0.0 --port "${PORT:-8000}" --ws-max-size 65536) &
pids+=($!)

stopping=0
stop_all() {
    kill -TERM "${pids[@]}" 2>/dev/null
}
trap 'stopping=1; stop_all' TERM INT

wait -n "${pids[@]}"
status=$?

stop_all
wait

# A requested stop is a success. A process that ended on its own is a failure,
# even if it reported success.
if [ "$stopping" -eq 1 ]; then
    exit 0
fi
[ "$status" -eq 0 ] && status=1
exit "$status"
