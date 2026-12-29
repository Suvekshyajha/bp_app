#!/usr/bin/env bash
# Starts the whole app for one evaluation, empty and with made-up secrets: Qdrant and the backend's own container.
# Used on GitHub (.github/workflows/ci.yml); works on any machine with Docker. From the repository root:
#   docker build -f backend/render/Dockerfile -t infomate-ci .
#   GROQ_API_KEY=... GEMINI_API_KEY=... bash backend/evals/ci_app.sh [port]
# It prints the EVAL_* settings that evaluate_rag.py needs. Stop it with: docker rm -f infomate-ci-app infomate-ci-qdrant
set -euo pipefail

port="${1:-8000}"
qdrant_image="$(grep -oE 'qdrant/qdrant:v[0-9.]+' "$(dirname "$0")/../../docker-compose.yml" | head -1)"
secret() { openssl rand -base64 32; }
password="$(openssl rand -hex 16)"

[ -n "${GROQ_API_KEY:-}" ] && [ -n "${GEMINI_API_KEY:-}" ] || { echo "GROQ_API_KEY and GEMINI_API_KEY are needed." >&2; exit 1; }

# One network for both, so Qdrant is on "this machine" for the app: it speaks plain http to no other
docker run -d --name infomate-ci-qdrant -p "127.0.0.1:$port:8000" "$qdrant_image" > /dev/null

# The keys go by name only, so they stand in no process list. The models and sizes are those of the running app
docker run -d --name infomate-ci-app --network container:infomate-ci-qdrant \
    -e GROQ_API_KEY -e GEMINI_API_KEY \
    -e QDRANT_URL=http://127.0.0.1:6333 \
    -e CHAT_ENCRYPTION_KEYS="$(secret)" -e RECORDS_ENCRYPTION_KEYS="$(secret)" -e SEARCH_HASH_KEY="$(secret)" \
    -e GROQ_MODEL=openai/gpt-oss-120b -e CARE_MODEL=openai/gpt-oss-120b -e REWRITE_MODEL=openai/gpt-oss-20b \
    -e PROMPT_BUDGET_CHARS=16000 -e DOC_BUDGET_CHARS=4000 -e RETRIEVAL_MIN_SIMILARITY=0.65 \
    -e HF_HUB_OFFLINE=0 -e OCR_ENABLED=false -e PWNED_CHECK=false -e EMAIL_VERIFICATION=false -e SIGNUP_INVITE_ONLY=false \
    -e CORS_ORIGINS=http://localhost:5173 infomate-ci > /dev/null

ready=""
for _ in $(seq 60); do
    # The health page is the orchestrator's alone: the chat, ingestion, records and model services take longer
    curl -fs -m 5 "http://127.0.0.1:$port/api/health" > /dev/null 2>&1 && docker exec infomate-ci-app python -c "
import socket
for port in (50051, 50052, 50053, 8100):
    socket.create_connection(('127.0.0.1', port), 3).close()" 2> /dev/null && ready=1 && break
    [ -n "$(docker ps -q -f name=infomate-ci-app)" ] || { echo "The app ended at its start." >&2; docker logs --tail 60 infomate-ci-app >&2; exit 1; }
    sleep 3
done
[ -n "$ready" ] || { echo "The app was not ready in time." >&2; docker logs --tail 60 infomate-ci-app >&2; exit 1; }

curl -fsS -m 30 -o /dev/null -H "Origin: http://localhost:5173" -H "Content-Type: application/json" \
    -d "{\"username\":\"Evaluation\",\"email\":\"evaluation@example.com\",\"password\":\"$password\"}" "http://127.0.0.1:$port/api/signup"

echo "EVAL_APP_URL=http://127.0.0.1:$port"
echo "EVAL_EMAIL=evaluation@example.com"
echo "EVAL_PASSWORD=$password"
