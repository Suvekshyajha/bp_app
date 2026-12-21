# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

INFO MATE is a chat app with cross-chat memory and document Q&A. `README.md` is the full reference for features, setup, environment variables and troubleshooting.

## Commands

### Run

```powershell
.\run-all.ps1        # Qdrant (Docker), records, retriever, ingestion API + worker, orchestrator, frontend
```

Manually: `docker compose up -d`, then `python main.py` in `backend/records`, `backend/retriever` and `backend/ingestion`, `python worker.py` in `backend/ingestion`, `uvicorn main:app --reload --port 8000` in `backend/orchestrator`, `npm run dev` in `frontend`. Ports: Qdrant 6333, records 50052, retriever 50051, ingestion 8100, orchestrator 8000, frontend 5173.

One-time setup (shared venv in `backend/.venv`): install `orchestrator/requirements-dev.txt`, `retriever/requirements.txt`, `ingestion/requirements.txt`, `records/requirements-dev.txt` and `pip install -e shared_common`. `run-all.ps1` prefers a service's own `.venv` over `backend/.venv`.

### Test, lint, build

Run backend tests from inside the service folder (`orchestrator`, `retriever`, `ingestion`, `records` or `shared_common`). The retriever tests start a real records service as a child process (`tests/conftest.py`), so `records_pb2*.py` must exist in `backend/records`. Per-service `.venv` folders may be incomplete; `backend/.venv` is the one to use. No Qdrant, Docker or real keys are needed, but some modules need a secret to exist at import time.

```bash
cd backend/retriever
GROQ_API_KEY=dummy ../.venv/Scripts/python.exe -m pytest
../.venv/Scripts/python.exe -m pytest tests/test_turn.py          # one file
../.venv/Scripts/python.exe -m pytest -k rewrite                  # by name

cd frontend
npm test
npx vitest run src/api.test.ts   # one file
npm run lint
npm run build                    # tsc type-check, then Vite build
```

CI (`.github/workflows/ci.yml`) runs the frontend, `shared_common` and all three services on pull requests and on pushes to `dev`, `main` and `langraph-implement`.

### gRPC code

`*_pb2*.py` files are generated and git-ignored. After editing `backend/proto`, regenerate into both services that use the contract (`chat.proto`: orchestrator and retriever; `ingest.proto`: orchestrator and ingestion; `records.proto`: records and retriever), from the repository root:

```bash
python -m grpc_tools.protoc -I backend/proto --python_out=backend/retriever --grpc_python_out=backend/retriever backend/proto/chat.proto
```

## Architecture

```
Browser (React/Vite) --REST + WebSocket--> orchestrator (FastAPI)
orchestrator --gRPC + service token--> retriever   --> Groq, Qdrant, chat database
orchestrator --gRPC + service token--> ingestion (API + worker) --> Qdrant, ingest database
retriever    --gRPC + service token--> records --> records database (journal, trackers, lists, budgets, rates)
```

- **orchestrator**: users, sessions, rate limits, origin checks, and relaying. It takes `user_id` from the session only. It never stores messages or calls the LLM.
- **retriever**: owns conversations and the whole chat turn. The internal services trust the `user_id` they are given, so every database lookup and Qdrant query must filter by it.
- **ingestion**: the API accepts uploads and writes a job row; the worker parses, chunks, embeds, encrypts and upserts, marking a document `ready` last. It never calls the retriever; Qdrant is the only link (ingestion writes document chunks, the retriever only reads them).
- **records**: owns journal entries, tracker lists, records, unit rates and budgets in its own database with its own keys (`RECORDS_ENCRYPTION_KEYS`, `RECORDS_DATABASE_URL`, `RECORDS_SERVICE_TOKEN`). It calls no outside service and re-checks every input (`validation.py`). The retriever reaches it only through `records_client.py` (provider "records"; `RecordsUnavailable` means nothing was saved or read, and chat goes on with fixed text for a message about records) and `records_convert.py`; it never opens the records database. Saving still waits for approval (`approve_facts`, an `interrupt()`). Data from before the split is copied once with `records/import_from_chat.py` (service stopped; needs both `CHAT_ENCRYPTION_KEYS` and `RECORDS_ENCRYPTION_KEYS`; `--dry-run` first; it never changes or drops the old tables, and a second run adds nothing).
- **shared_common** (package `common`): encryption, embeddings (Gemini dense, BM25 sparse), prompt sanitising, service auth, logging, database engine. Modules such as `retriever/crypto.py` and `retriever/embeddings.py` only re-export it.

A new field or action in chat history usually spans `chat.proto`, `retriever/repository.py` and `main.py`, `orchestrator/chat_client.py` and `history.py`, then `frontend/src` (`types.ts`, `api.ts`, hooks, components).

### The chat turn (retriever)

The `turn` package holds the LangGraph nodes, one module per part of the turn (`turn/__init__.py` lists them); `turn_graph.py` holds only the wiring:

```
check_input -> check_replay -> cut_old -> read_tracker -> load_history -> rewrite_question -> split_question -> plan_search
  -> [retrieve_chat | retrieve_part x N -> merge_parts | assess_care] -> review_search -> (retry_search, once, if documents gave nothing)
  -> search_web -> emit_context -> save_question -> generate
  -> propose_facts -> approve_facts (pauses) -> save_facts
```

`check_input` can end in `refuse`, `check_replay` in `replay`, and `propose_facts` ends when there is nothing to propose. `read_tracker` hands a number record, a correction or a total question to `answer_tracker` (fixed-text reply; for a record or correction it proposes a card and continues to `approve_facts`, else it ends).

- Facts about the user are never saved without approval: `approve_facts` is a LangGraph `interrupt()`, resumed by `turn.resolve_facts` (HistoryService `ResolveFactProposal`). The graph's checkpointer (`graph_store.saver`) runs with `durability="exit"`; each run gets a new thread id, a paused thread is kept as one encrypted `graph_threads` row, and any other thread is deleted. Deleting or forgetting a question removes its proposal and paused thread (`facts_repo.drop_sources`).

- Web search (`turn/online.py`, package `websearch`) is off unless the message asks for it. Only the four fixed API hosts are contacted; never fetch a URL from a result. The deciding model sees user questions only. Web sources are numbered after the document excerpts and saved with the answer.
- `split_question` asks the model only for a multi-part question with 2+ documents in scope (`turn/planning.py`); `route_parts` sends one `Send("retrieve_part")` per part (always at least one, so the join never waits for a node that did not run), `merge_parts` joins them. `part_results` is the only state key with a reducer. A part's `document_ids` of None means the whole library.
- A node lives in the `turn` module for its part (`guard`, `replay`, `memory`, `tracker`, `rewrite`, `planning`, `search`, `care`, `online`, `answer`, `approval`); `run._graph_nodes()` collects every `node_*` from those modules, so a new node module must be added to `_NODE_MODULES`. `turn_graph.py` must not import `turn` at load time.
- Tests patch a name on the module that uses it (`turn.answer.stream_response`, `turn.memory.store_message`, `turn.shared._writer`). `turn/__init__.py` exports only the public API, so a patch on `turn` itself fails instead of silently doing nothing. Inside the package, call a sibling's patchable helper through its module (`memory._retrieve(...)`, `shared._writer()`), never import it by name.
- `tests/test_turn_graph.py` asserts the exact nodes, edges and log-line count, so graph changes need test updates.
- Test fakes for `stream_response` have narrow signatures, so `node_generate` passes optional arguments only when they have a value.
- `save_question` runs after the searches so a question cannot retrieve itself. `generate` both streams and saves, so a stopped answer is still kept.
- The browser's `user_message_id` is the idempotency key. Edit, regenerate and retry delete that message and everything after it.
- LLM calls per question: rewrite, care level and answer on the answer's path; fact proposal after it; chat summary and, for a new chat, its title (`chat_title.py`, user messages only) in the background. A "summarize this" request about chosen documents that do not fit the prompt adds one call per group of chunks (`doc_summary.py`, cached in memory, never on disk). It waits at most 45 s (the browser gives up after 70 s of silence) and lets the rest finish in the background. Its parts are marked `whole_document`, which makes `build_document_block` shorten every part instead of dropping the last ones. A failed call other than the answer must not break the chat. A short message with a number that looks like a record adds one low-cost extraction call (`llm.extract_records`, step "tracker").
- `read_tracker` asks the model first what a message is for (`understand.py`: Tracker, Journal, upload or chat) and uses `llm.reader_client` (the `GROQ_FALLBACK_API_KEY` first, then the main key). It falls back to the code rules only when that call fails or `UNDERSTAND_ENABLED=false` (as in tests). Code checks the reading: amounts must be in the user's words, a unit may come from their past records (shown on the card), replies are fixed text, and only the app's own questions and the user's answers to them are sent as context. The rules described below are that fallback and still run the commands.
- Number trackers (`turn/tracker.py`, `tracker_parse.py`, `tracker_repo.py`; page `/expenses`): `read_tracker` is code first, and only a short message with a number makes the extraction call, which copies words only. Numbers in digits, words or with a size word are read by `tracker_numbers.py`. What the model returns is used only if it is also in the user's own words (`tracker_parse.ground`), so a missing amount or category is asked about, never guessed. Totals are added up in Python from the saved records (amount, unit and category are encrypted, so SQL cannot sum them; cap `MAX_RECORDS_PER_USER`) and the reply is fixed text, never model text. Amounts are `Decimal` in the database but text in graph state and card items, because the checkpoint serialiser refuses `Decimal` and `date`. A record is saved only after the card is approved, under `uuid5(user_message_id, index)`, so approving twice saves one; a correction updates the latest record of the chat and changes only the fields the user stated. Edits on the card are checked again and an invalid one keeps the proposed value; a cleared unit is sent as `-` because an empty unit means "as proposed". The page saves under a browser-made UUID (`PUT /api/records/{id}`), so a retry cannot add a second record. A record with no unit is asked about too (`ground(need_unit=True)`; "no unit" skips it). An answer to one of our fixed questions (`tracker_parse.question_kind`) is joined to the user messages before it in `turn/tracker._followed` (at most `MAX_CHAIN`), so a question-and-answer completes one record. A list (`tracker_parse.looks_like_list`: 2+ lines, most with a number) goes through the same single extraction call; up to `MAX_RECORDS_PER_MESSAGE` (20, the approval cap) items; one `unit_all` question covers every item with no unit (`ground` reports a `count`), and an answer is worded to name its item (`answer_phrase`, "the 300 was for coffee"). "Change my lunch to 500" finds the record by category and day in `_find_target` (one match gives an update card, several or none give a fixed-text reply); only categories the user already has count, so "change my password to 12345" stays ordinary chat.
- Tracker lists (`tracker_lists.py`; `TrackerList` model; page tabs in `ExpensePage`): a record has a `list_id`, a `done` flag (checklist items) and an encrypted `detail` (workouts: sets, reps, weight, weight_unit, minutes; `tracker_workout.py`). The default "Expenses" list is made lazily by `default_id` (records saved before lists existed are moved into it), so any read that runs for every chat message (`workout_names`) must never create it. `find_in_text` matches whole list names in the user's own words (longest wins, no fuzzy match); with no list named a record goes to the default list, and a card whose list was deleted saves nothing rather than falling back. `kind` is `spending` or `workout`; `checklist` is fixed at creation and lets a price be 0 (`check_amount(allow_zero=True)`, also for a workout with details). The extraction call gets the list names only when there is more than one list, and the workout fields only when the target list is a workout list (`llm.extract_records(..., lists=, workout=)`); `tracker_workout.grounded` keeps a detail only if that number is in the user's message. A workout with details skips `find_repeat`. Totals and the month/training views come from the server's records, never the model. A bare "I went to the gym" (`tracker_parse.is_workout_visit`, code only) stays ordinary chat, and `node_generate` appends the fixed `workout_offer` to the answer when a workout list exists; the reply is read as a follow-up to it (question kind "offer", found at the end of the answer). "Add a new list" in chat is read by code (`tracker_newlist.py`, no model call, no card): it asks for the name and whether it is a checklist, skipping what was already said; "a list of movies" stays ordinary chat.
- List budgets (`tracker_budget.py`, `tracker_budget_chat.py`, `tracker_tick.py`, `tracker_rates.py`; `BudgetCard` in the chat): a spending list can have a budget (`TrackerList.budget`, `budget_unit`, encrypted). Only the budget is stored: spent, planned and remaining are worked out from the records on every read (`tracker_budget.status`, Decimal, in Python), so an edit, delete, untick or retried save cannot make them drift. On a checklist only ticked items are spent; unticked priced items are "planned"; an item with price 0 needs one before it is ticked on a budgeted list (`How much was the {name}?`, `tracker_tick.PRICE_ASKED`). A record in another unit is converted with a rate the user typed ("1 INR = 1.6 Rs", `UnitRate`, both directions, no chaining, cap 50, rounded to 0.01 per record); with no rate it is left out and the sentence asks for one. No outside rate service is called, and a rate found by web search only counts once the user types it. Budget text, ticks and totals are code, never model text: `tracker_budget_chat.reply` (set, change, remove, ask) and `chat_actions.tick_reply` ("tick milk", "I bought milk for 60", the answer to the price question) run first in `read_tracker` via `_budget_first`, add no graph node and no model call, and a message that merely mentions a budget stays ordinary chat (`tracker_budget_chat.only_talks`: "my budget is too high, I spent 300 on lunch" is never an expense). A budget question never changes anything: "how do I remove it?" is told how, "should my groceries budget be 8000?" asks first (`CONFIRM`, then "yes"), and a lone word where the number should be ("is abc") is refused. Each sentence of a message with several budgets is read on its own; a name that is no list gets `NO_NAMED`, not a guess. With documents chosen only an order about a budget is read by code (`is_command`), so the model never claims it changed one. Ticking (`chat_actions.tick`): the item's words are matched in lower case with politeness and "all" taken out; with several items of one name one is ticked (the oldest) unless the user says "all", and an item already ticked says so with no card. `set_price` ("set the price of milk to 60", "... priced 70 to 80" picks one of several) accepts 0, refuses a negative or a word with a reason, and only a message with a verb counts; a price of 0 is also valid as the answer to "How much was the milk?", which is read before the budget reader. A delete may name the record's price ("delete milk priced 70"). Adding an item already waiting on a checklist ("add milk to groceries") is not done twice. The card is a `BudgetShown` event after `Done`, saved on the assistant message (`messages.cards`, encrypted JSON, at most 5, one per list); after an approved save `approval._save_records` reports the lists it wrote to (`recorded_lists`) and `main._budget_cards_after_save` stores and returns their cards. Ticking in the card is `TickBudgetItem` (adds a fixed-text confirmation message to the chat, no search index); `GetBudgetStatus` is the refresh. In the browser the newest card per list in the open chat is live (tick boxes, refresh on focus); older ones are read-only snapshots labelled "as of". The Tracker page shows the open spending list's budget too (`BudgetSummary`, from `GET /api/budgets/{list_id}`, looked at again after every load of the records and when the window gets focus; no budget or a failed look shows nothing). Both gRPC calls and the orchestrator routes (`/api/budgets/{list_id}`, `/api/budgets/items/{record_id}`) take `user_id` from the session and answer NOT_FOUND for another user's chat, item or list.
- Other page actions typed in chat (code only, no model call, all run in `read_tracker` before the model reads the message): `tracker_rename.py` renames a list at once ("rename my groceries list to Shopping"; a journal is not renamed), `memory_chat.py` deletes a memory (the same "yes" check as other deletes, `chat_actions._plan` calls `memory_chat.plan`) or changes one at once. A memory is found only when exactly one of the user's memories holds every word typed, so nothing is guessed; "forget that ..." with no match stays ordinary chat. `tracker_newlist` also reads settings after a name ("make a list called Groceries: spending list, checklist ON, no budget"); if any setting is not understood the whole text stays the name, and `tracker_budget_chat.concerns` steps aside for a list request. Journal summaries and searches already go through `turn/journal.py` (`journal_dates.read_question`, model-written from entries only); a verb there counts only when the journal is named. Not done from chat on purpose: file upload and export (need a file), the workout weekly goal (kept in the browser, not the server), deleting chats and documents (buttons confirm them).
- `tests/test_chat_service.py` loads a copy of the service with fake `llm`, `doc_retrieval` and others; a new module that imports one of those must be added to its `names` list, or later tests get the copy holding the fakes.
- Every new model call records its tokens with `common.usage.record(step, model, response.usage)`. Citation labels that point at no excerpt are removed in code (`retriever/citations.py`) before an answer is saved.

### Memory and prompt

- `context_policy.select_past` decides which found messages reach the model: from other chats no old assistant answers, nothing while documents are chosen (both lifted when the question asks about earlier talk), and only a few matches near the best one. Prompt blocks run from least to most trusted, documents nearest the question.
- Message search covers all of a user's chats. Forgotten messages (`Message.forgotten`) must stay out of history, the search index, search results and saved sources, including when sources are read back.
- `llm.py` builds the prompt: the system prompt, trimmed history, and delimited reference blocks. Stored or uploaded text is untrusted and goes through `common.sanitize`. A 413 from Groq is retried with less context.
- Care levels (`normal`, `sensitive`, `grief`, `risk`) change the tone. Helpline text comes only from `CRISIS_HELPLINE_TEXT`; the model must never write phone numbers.

### Outside calls (Groq, Gemini, Cohere, web search)

- Every call to an outside service goes through a `common.resilience` provider (`resilience.provider("groq")`, `"gemini"`, `"cohere"`, one per web search service). It counts the call by outcome (`ok`, `timeout`, `connection`, `server`, `rate_limit`, `client`, `refused`, `busy`, `cancelled`, `other`), times it (histogram), limits calls at once (`{NAME}_MAX_CONCURRENT`, waits `{NAME}_QUEUE_SECONDS`, then `ProviderBusy`) and keeps a circuit breaker (`{NAME}_BREAKER_FAILURES` timeouts, connection errors or 5xx in a row open it for `{NAME}_BREAKER_COOLDOWN_SECONDS`; then one test call; a 429 or 4xx shows the provider is up and never opens it). `RESILIENCE_ENABLED=false` keeps the counting and turns the limit and the breaker off. Each call writes one log line (`provider call provider= op= outcome= ms= in_flight=`): counts and timings only, never text.
- Groq: `llm.async_client`, `care_client` and `reader_client` are wrapped by `groq_guard.wrap` after `groq_backup.wrap`, so the backup key and models answer a 429 inside one guarded attempt. It retries connection errors, 5xx and timeouts (`GROQ_ATTEMPTS`, `GROQ_RETRY_BUDGET_SECONDS`, wait = random up to 0.5 x 2^attempt, never under a Retry-After), never a 429 or a 4xx (the 413 shrink in `stream_response` still sees the original error). A stream holds its slot until it ends, fails or is dropped (`weakref.finalize`); once text has started it is not retried. A refused call is `resilience.CircuitOpen` (gRPC UNAVAILABLE) and a full queue `ProviderBusy` (RESOURCE_EXHAUSTED); a person at risk still gets the fixed fallback text. Tests that fake `llm.async_client.chat.completions.create` still work (the wrapper keeps that attribute).
- Gemini embeddings (`common/embeddings._post`) use the same provider with a jittered wait; `embed_query` keeps recent query vectors in a small cache (`EMBED_QUERY_CACHE_SIZE`, `EMBED_QUERY_CACHE_SECONDS`; keys are hashes, no question text). A refused or busy Gemini is an `EmbeddingError`. Cohere rerank and each web search service return nothing instead of waiting when refused.
- `common.metrics` serves a dashboard at `/` (`common/dashboard.html`: one self-contained page, no outside files, it polls `/metrics.json` every 2 s and keeps its own trend in the browser; it holds no numbers itself, so it is served without the token and sends the token with its own fetches), `/metrics` (Prometheus text) and `/metrics.json` from each long-running process on its own port (`METRICS_PORT`: retriever 9101, ingestion worker 9102, `0` = off; `METRICS_HOST` default 127.0.0.1; any other host needs `METRICS_TOKEN`). It adds the model token totals from `common.usage`. `start(port, name)` names the service on the page. The page shows only counts and times, never text a user wrote. A new outside call should use a provider and `call.status(code)` for replies that do not raise. Test conftests call `resilience.reset()` before each test, so breakers and caches never leak between tests.

### Data

- SQLite by default, Postgres when `DATABASE_URL` is set. There is no migration tool: new retriever columns go in `NEW_COLUMNS` in `retriever/database.py`.
- Scanned PDF pages are read with OCR inside the parser child (`pdf_media.py`, `ocr.py`); pictures are only collected there, and the worker asks for captions (`captions.py`, off without `CAPTION_MODEL`). Tests patch `ocr.ocr_page` and `captions.caption_image`.
- Original uploads are kept only when `STORAGE_BUCKET` is set (`ingestion/file_store.py`): encrypted with `encrypt_bytes`, stored before the job row exists, removed before the row on delete. Tests use a fake S3 client in `file_store._client`.
- Message text, titles and document text are encrypted at rest. The retriever and ingestion need the same `CHAT_ENCRYPTION_KEYS`.
- SQL is the source of truth for messages; Qdrant indexing happens in the background. When deleting or forgetting, remove search points first so a failure can be retried safely.
- Never log question, answer or document text, or file names.
- A search hit is used only if its message still exists in SQL (`repository.usable_ids`); tests with made-up hits get the older forgotten-only rule from a fixture in `tests/conftest.py`.
- Deleting a document calls HistoryService `EraseDocument` first, then ingestion. Entries in saved sources keep their positions because `[C1]` labels point at them.
- Anything writing sparse vectors goes through `common.search_keys` (`keyed_sparse`, `keyed_mark`).

## Deployment

The frontend is on Vercel (`vercel.json`). The whole backend runs as one Render container (`render.yaml`, `backend/render/`), which generates its own service tokens at start. `deploy/codespaces/` is a separate setup.
