# run-all.ps1  -  starts the whole Day2 BP Chat app for a demo.
#
# Run from the project root:
#     .\run-all.ps1
# If PowerShell blocks the script:
#     powershell -ExecutionPolicy Bypass -File .\run-all.ps1
#
# It starts, in this order (each one waits for the previous one):
#     1. Qdrant            (Docker, port 6333), and Redis (6379) when .env sets REDIS_PASSWORD
#     2. Records service   (gRPC, port 50052)   - new window
#     3. LLM service       (gRPC, port 50053)   - new window (the only process with model keys)
#     4. Retriever         (gRPC, port 50051)   - new window
#     5. Ingestion service (gRPC, port 8100)    - new window
#     6. Ingestion worker  (no port)            - new window, BelowNormal priority
#     7. Orchestrator      (FastAPI, port 8000) - new window
#     8. Frontend          (Vite, port 5173)    - new window
# Then it opens http://localhost:5173 in your browser.
#
# To stop: close the seven windows (or press Ctrl+C in each), then run:
#     docker compose --profile redis down

$ErrorActionPreference = "Stop"

$Root         = $PSScriptRoot
$Backend      = Join-Path $Root "backend"
$Retriever    = Join-Path $Backend "retriever"
$Records      = Join-Path $Backend "records"
$Llm          = Join-Path $Backend "llm"
$Orchestrator = Join-Path $Backend "orchestrator"
$Ingestion    = Join-Path $Backend "ingestion"
$Frontend     = Join-Path $Root "frontend"


function Write-Step($text) {
    Write-Host ""
    Write-Host "==> $text" -ForegroundColor Cyan
}

function Fail($text) {
    Write-Host ""
    Write-Host "ERROR: $text" -ForegroundColor Red
    exit 1
}

# Finds the Python of the service's own .venv, or the shared backend\.venv
function Get-VenvPython($serviceDir) {
    $candidates = @(
        (Join-Path $serviceDir ".venv\Scripts\python.exe"),
        (Join-Path $Backend ".venv\Scripts\python.exe")
    )

    foreach ($candidate in $candidates) {
        if (Test-Path $candidate) { return $candidate }
    }

    Fail "No virtual environment found for '$serviceDir'. Create one and run: pip install -r requirements.txt"
}

# Waits until something is listening on a port
function Wait-ForPort($port, $name, $timeoutSeconds) {
    $deadline = (Get-Date).AddSeconds($timeoutSeconds)

    while ((Get-Date) -lt $deadline) {
        try {
            # With the address given here it tries IPv6 too: Vite may listen on ::1 only
            $client = New-Object System.Net.Sockets.TcpClient("localhost", $port)
            $client.Close()
            Write-Host "    $name is ready on port $port" -ForegroundColor Green
            return
        }
        catch {
            Start-Sleep -Seconds 2
        }
    }

    Fail "$name did not start on port $port within $timeoutSeconds seconds. Check its window for errors."
}

# A service left from an earlier start keeps its port, so the new one could not start and the old code would go on running
function Assert-PortsFree($ports) {
    $busy = @($ports | Where-Object { Get-NetTCPConnection -LocalPort $_ -State Listen -ErrorAction SilentlyContinue })

    if ($busy.Count -gt 0) {
        Fail "Already running on port $($busy -join ', '). Close the windows of the last start first, then run this again."
    }
}

# Waits until the API health check answers
function Wait-ForApi($url, $timeoutSeconds, $window = "orchestrator") {
    $deadline = (Get-Date).AddSeconds($timeoutSeconds)

    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-RestMethod -Uri $url -TimeoutSec 3
            if ($response.status -eq "healthy") {
                Write-Host "    API is healthy ($url)" -ForegroundColor Green
                return
            }
        }
        catch {
            Start-Sleep -Seconds 2
        }
    }

    Fail "The API did not answer at $url within $timeoutSeconds seconds. Check the $window window."
}

# Opens a new PowerShell window that runs one command in one folder
# -LowPriority: the window itself is set to BelowNormal BEFORE the command starts,
# and a process inherits the priority class of the process that starts it, so the
# command never runs at normal priority.
function Start-InWindow($title, $folder, $command, [switch]$LowPriority) {
    $priority = ""
    if ($LowPriority) { $priority = "(Get-Process -Id `$PID).PriorityClass = 'BelowNormal'; " }
    $inner = "$priority`$Host.UI.RawUI.WindowTitle = '$title'; Set-Location '$folder'; $command"
    Start-Process powershell -ArgumentList "-NoExit", "-Command", $inner | Out-Null
}


# ---------- 0. Checks ----------
Write-Step "Checking requirements"

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Fail "Docker is not installed or not in PATH. Install Docker Desktop."
}

docker info *> $null
if ($LASTEXITCODE -ne 0) {
    Fail "Docker is installed but not running. Start Docker Desktop and try again."
}

if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    Fail "Node.js / npm is not installed or not in PATH."
}

if (-not (Test-Path (Join-Path $Orchestrator ".env"))) {
    Fail "Missing backend\orchestrator\.env (copy .env.example and set GROQ_API_KEY and SECRET_KEY)."
}

if (-not (Test-Path (Join-Path $Retriever ".env"))) {
    Fail "Missing backend\retriever\.env (it needs QDRANT_URL=http://localhost:6333)."
}

if (-not (Test-Path (Join-Path $Records ".env"))) {
    Fail "Missing backend\records\.env (copy .env.example. It needs RECORDS_ENCRYPTION_KEYS and RECORDS_SERVICE_TOKEN, and the orchestrator's .env needs the same RECORDS_SERVICE_TOKEN: only the orchestrator calls records)."
}

if (-not (Test-Path (Join-Path $Llm ".env"))) {
    Fail "Missing backend\llm\.env (copy .env.example. It needs GROQ_API_KEY and LLM_SERVICE_TOKEN, and the retriever's .env needs the same LLM_SERVICE_TOKEN)."
}

if (-not (Test-Path (Join-Path $Ingestion ".env"))) {
    Fail "Missing backend\ingestion\.env (copy .env.example. It needs INGEST_SERVICE_TOKEN, the same value as in the orchestrator, and the same CHAT_ENCRYPTION_KEYS as the retriever)."
}

Assert-PortsFree @(50051, 50052, 50053, 8100, 8000, 5173)

$RecordsPython      = Get-VenvPython $Records
$LlmPython          = Get-VenvPython $Llm
$RetrieverPython    = Get-VenvPython $Retriever
$OrchestratorPython = Get-VenvPython $Orchestrator
$IngestionPython    = Get-VenvPython $Ingestion
Write-Host "    All checks passed" -ForegroundColor Green


# ---------- 1. Qdrant ----------
Write-Step "Starting Qdrant (Docker)"

# Redis is optional: it is started only when .env in the project root sets REDIS_PASSWORD
$RootEnv  = Join-Path $Root ".env"
$UseRedis = (Test-Path $RootEnv) -and [bool](Select-String -Path $RootEnv -Pattern '^\s*REDIS_PASSWORD\s*=\s*\S' -Quiet)

Push-Location $Root
if ($UseRedis) { docker compose --profile redis up -d } else { docker compose up -d }
$composeExit = $LASTEXITCODE
Pop-Location
if ($composeExit -ne 0) { Fail "docker compose failed. Check docker-compose.yml in the project root." }

Wait-ForPort 6333 "Qdrant" 60
if ($UseRedis) { Wait-ForPort 6379 "Redis" 60 }

# The help answers (help_cache.py) go into Redis when .env also sets REDIS_HELP_PASSWORD. Without them chat works as before
if ($UseRedis -and (Select-String -Path $RootEnv -Pattern '^\s*REDIS_HELP_PASSWORD\s*=\s*\S' -Quiet)) {
    Push-Location $Retriever
    & $RetrieverPython help_cache.py
    if ($LASTEXITCODE -ne 0) { Write-Host "    Chat goes on without the help answers" -ForegroundColor Yellow }
    Pop-Location
}


# ---------- 2. Records service ----------
Write-Step "Starting Records service (gRPC)"
Start-InWindow "Records service (gRPC :50052)" $Records "& '$RecordsPython' main.py"

Wait-ForPort 50052 "Records service" 60


# ---------- 3. LLM service ----------
Write-Step "Starting LLM service (gRPC)"
Start-InWindow "LLM service (gRPC :50053)" $Llm "& '$LlmPython' main.py"

Wait-ForPort 50053 "LLM service" 60


# ---------- 4. Retriever ----------
Write-Step "Starting Retriever (gRPC) - the first start is slow, it loads the embedding models"
Start-InWindow "Retriever (gRPC :50051)" $Retriever "& '$RetrieverPython' main.py"

Wait-ForPort 50051 "Retriever" 300


# ---------- 4. Ingestion service ----------
Write-Step "Starting Ingestion service (gRPC)"
Start-InWindow "Ingestion service (gRPC :8100)" $Ingestion "& '$IngestionPython' main.py"

Wait-ForPort 8100 "Ingestion service" 120


# ---------- 5. Ingestion worker ----------
# The worker is what turns an uploaded document from pending into ready. It runs at
# BelowNormal priority so that reading a big PDF does not slow the live chat.
Write-Step "Starting Ingestion worker (low priority)"
Start-InWindow "Ingestion worker (BelowNormal)" $Ingestion "& '$IngestionPython' worker.py" -LowPriority


# ---------- 6. Orchestrator ----------
Write-Step "Starting Orchestrator (FastAPI)"
Start-InWindow "Orchestrator (FastAPI :8000)" $Orchestrator "& '$OrchestratorPython' -m uvicorn main:app --reload --port 8000 --ws-max-size 65536"

Wait-ForApi "http://localhost:8000/api/health" 90


# ---------- 7. Frontend ----------
Write-Step "Starting Frontend (Vite)"

if (-not (Test-Path (Join-Path $Frontend "node_modules"))) {
    Write-Host "    node_modules not found, running npm install first..." -ForegroundColor Yellow
    Push-Location $Frontend
    npm install
    $npmExit = $LASTEXITCODE
    Pop-Location
    if ($npmExit -ne 0) { Fail "npm install failed." }
}

# Port 5173 is fixed because the backend CORS setting only allows that address
Start-InWindow "Frontend (Vite :5173)" $Frontend "npm run dev -- --port 5173 --strictPort"

Wait-ForPort 5173 "Frontend" 60


# ---------- Done ----------
Write-Step "Everything is running"
Write-Host "    App:          http://localhost:5173"
Write-Host "    API docs:     off (set API_DOCS=true in backend\orchestrator\.env)"
Write-Host "    API health:   http://localhost:8000/api/health"
Write-Host "    Ingestion:    localhost:8100 (gRPC)"
Write-Host "    Records:      localhost:50052 (gRPC)"
Write-Host "    LLM service:  localhost:50053 (gRPC)"
Write-Host "    Qdrant:       http://localhost:6333/dashboard"
Write-Host ""
Write-Host "    To stop: close the 7 windows, then run: docker compose --profile redis down"
Write-Host ""

Start-Process "http://localhost:5173"