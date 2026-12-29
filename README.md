# INFO MATE

A chat app with a memory. You talk to an AI assistant, and it can remember what you said earlier, even in another chat. When you ask a question, the app searches your older messages from all your chats for anything relevant and gives it to the AI along with your question. Everything that is saved is **encrypted**, so a copy of the database or of Qdrant's storage is unreadable without the server's key.

> **Status: work in progress.** The chat pipeline, sign up / login, saved chat history, rate limiting, encryption at rest, document and picture upload with questions about them, optional web search with sources, service-to-service tokens (with optional TLS), request-traced logging, continuous integration and automated tests are built. Also built: rolling chat summaries, long-term facts about the user that are saved only after the user approves them, cross-encoder reranking, a search retry when nothing is found, and per-IP and per-account rate limits.

## Features

- **Sign up and login:** create an account with a name, email and password. Passwords are stored hashed (argon2), never as plain text, and the most commonly guessed ones are refused at sign-up.

- **Cookie-based sessions:** login uses an HttpOnly session cookie. A session lasts 12 minutes and restarts while you use the app, so only idle users are logged out. No login lasts longer than 24 hours (`SESSION_MAX_HOURS`).

- **Secure chat connection:** the chat WebSocket checks both the website that opened it (Origin) and your session cookie. A bad or expired session closes the connection and logs you out automatically.
- **Protection from other websites (CSRF):** every API request that changes data (POST, PUT, PATCH, DELETE) must come from an address in `CORS_ORIGINS`, checked by its Origin header (or Referer). Other sites get 403, so they cannot, for example, upload a document into your account while you are logged in. When the cookie is `SameSite=none`, a request with neither header is also refused.

- **Chat with an AI:** your messages are answered by an AI model (Groq, `openai/gpt-oss-120b`).

- **Live answers:** the answer is streamed token by token, and you can stop it halfway (the part already written is kept). Up to 3 different chats can answer at the same time.

- **Chat titles:** a new chat first shows your first message, then the AI replaces it with a few words saying what it is about (one small extra model call; a greeting waits for your first real question; set `CHAT_TITLES_ENABLED=false` to turn it off). No two of your chats share a title: a repeat is numbered (`abc`, then `abc (2)`).
- **Continue a long chat:** when a chat reaches 40 messages (yours and the assistant's together) a banner offers **Continue in a new chat**. The new chat gets the same title with a number (`abc` becomes `abc (2)`, then `abc (3)`), starts from a summary of the old one, and links back to it. Pressing the button again opens the same new chat. If you forget or delete a message in the old chat, the new chat's summary is cleared at once and rebuilt without it; if the old chat is deleted the summary is dropped. A new chat that only starts with the same words keeps its plain title.

- **Edit, regenerate and retry:** edit a question you already sent, ask for a new answer to it, or press **Retry** if it failed or got no answer. Sending the same message id again returns the saved answer instead of asking the model a second time.

- **Memory across chats:** the app searches the older messages of all your chats by meaning and keywords and gives the relevant ones to the AI, on top of the current chat's recent history. Tell it something in one chat, then ask about it in a new one. Deleting a chat erases its messages, removes them from this search and from the saved sources of other answers. Replies elsewhere that already repeated the information are not changed.

- **Forget a message:** press **Forget** under your question, or send "forget this" to forget your last one. After you confirm, the AI no longer uses that question or its reply as history, memory or a source, in any chat. Both stay visible, marked as forgotten, and **Remember** undoes it. Replies elsewhere that already repeated the information, and the chat title, are not changed.

- **Chat summaries:** when a chat gets long, its oldest turns are folded into a short encrypted summary in the background (after the answer, so replies are not slower). The AI gets the summary plus the recent messages, so it still knows how the chat started. Editing, regenerating or forgetting a message the summary covers resets it.

- **Facts about you, with your approval:** after an answer, the app looks for short, lasting facts you stated about yourself (for example "Prefers Python" or "Lives in Pokhara") and shows them in a card under the answer: **Remember this about you?** Untick, edit or reject each one; **nothing is saved until you say yes**. A new fact that contradicts an old one replaces it. Sensitive facts (health, money, religion and similar) are only proposed when you ask the app to remember them, and nothing is taken from grief or crisis messages. Saved facts are used in every chat when they are relevant.

- **Number trackers (Tracker):** log things with a number, such as "Spent 450 on lunch" or "Ran 5 km in 28 min", as records with an amount, unit, category and date, kept in named lists such as Expenses, Groceries or Workouts. In chat the app shows exactly what it will save and saves nothing until you approve; on the **Tracker** page you add, change and delete records by hand. Totals ("how much did I spend on food this week?") are added up from the saved records, never worked out by the AI. See [Number trackers](#number-trackers).
- **More list kinds (Tracker):** besides spending and workout lists there are **habit** lists (a streak per habit, "Done today" in one click), **measure** lists that add up (water) or average (sleep), and **reading** lists (books finished). Each shows its own summary on the Tracker page and on Insights; in chat, "meditated in Habits" and "finished Dune in Books" give the usual approval card, and "drank 500 ml in Water" goes into a measure list you name. They need `RECORDS_EXTRA_KINDS_ENABLED=true` in the records service's `.env`; with it off, lists of these kinds cannot be made, and ones already made keep working.
- **Insights:** one page (`/insights`, with a month picker) that opens with four tiles: **Spent**, **Trained**, **Wrote** and **Mood**. Choosing one jumps to the part that explains it. A **month calendar** always shows, with a diamond for spending, a circle for training and a square for writing; choose a day to see everything you saved on it, journal entries too. **Money:** what you spent, in one currency at a time, added up from every list except workouts and grouped by type, item or list, with one total at the bottom. Each group is a bar that opens to its entries. The AI only sorts item names into types such as Food or Transport; it never sees an amount, and the sums are worked out in code. Next to it are what you bought, what has no price yet, and your budgets. **Habits:** training by exercise (bars that open too), and the things you track (water, sleep, habits, books, and quantities such as packets of milk). **Journal and mood:** the days you wrote and your mood week by week. A part with nothing in it says what to do and links there. Only currencies count as money; an entry with no unit counts only if you never name a currency, and otherwise the page says how many were left out. The day-by-day chart and the average a day wait for 5 days with spending. A running month is compared with the same days of last month, a finished one with the whole month before, and only when that month has something to compare. A checklist item counts once it is ticked, "Rs" and "rs" are one currency, and different currencies are never added together. Everything is added up in the browser: no AI, no new storage, no guess about the rest of the month. A mood pattern appears only with enough days and a clear difference, and says "tends to", never "because".
- **Weekly review (Insights):** the last full week, Monday to Sunday, against the one before: spending per currency, days trained and written, and mood when three days have one. Shown with the running month, added up in the browser like the rest of the page.
- **Reminders and recurring expenses (Tracker):** see their own sections below.
- **Three kinds of quiz:** multiple choice, fill in the blank (a sentence of your notes with a word missing; a small spelling slip still counts) and short answer (AI shows which key points you had, and you can correct it).
- **Study progress by topic:** the Topics tab of the Study page shows how many cards of each topic you know (they come back only after 21 days or more), what is due and how often you forgot them, the weakest topic first. "Review" goes through the due cards of that topic only.
- **Insights keeps up with the Tracker:** a change made in the Tracker or the chat shows on an open Insights page at once, in other tabs too; a change from another device shows when you come back to the page. The spending is divided by list first, in a circle with the exact amounts under it. An amount saved without a currency counts when you use only one currency, and the page says so. Items still to buy and lists that add nothing yet are listed with the reason.

- **Facts tab:** **What the AI remembers → Facts** lists every fact. Add, edit or delete any of them, or delete them all. Facts waiting for your approval are listed there too. A fact goes away when the messages it came from are forgotten or deleted, unless you edited it yourself.

- **Light and dark mode:** the sun or moon button at the top switches between them. The choice is remembered in the browser; until you choose, the device setting is used.
- **Go to (Ctrl+K, or ⌘K on a Mac):** a small search box that opens any page. It also knows other words for a page, so "mood" finds the Journal and "budget" finds the Tracker. It keeps to the same rules as the menu: unsaved writing is asked about first, and it stays closed while an answer is being written.
- **Small touches:** a greeting by name and time of day in an empty chat, a colour of your own for your initial, the page name on the browser tab, and a short burst when you finish a habit, a checklist item or the day's flashcards. All movement is left out when the device asks for less motion.

- **What the AI remembers:** the button in the sidebar lists your questions from all chats. You can search them by topic, use **Find related** to spot the same information elsewhere, and **Forget** or **Remember** each one.

- **Private memory:** search is filtered by your user id, so you only ever get your own messages.

- **Sensitive topics:** each new message is classed as normal, sensitive, grief or risk, and the answer's tone follows. The system prompt also carries basic safety rules for risk to life. If the classification fails, a short list of English risk phrases is used instead. A refused message that sounds like a risk gets a safety reply rather than the refusal. If the answer model fails on a risk message, a fixed safety reply is sent instead of an error. Helpline text is shown only if you set `CRISIS_HELPLINE_TEXT`. No person monitors the chats, and the classification can be wrong.

- **Dated memories and privacy notice:** past messages reach the AI with the date they were written, and the chat screen says that messages go to outside AI services. The sign-up screen explains this before an account is made.

- **Encrypted at rest:** message text and chat titles are encrypted before they are written to SQLite, and the message text stored in Qdrant is encrypted too. Only the retriever holds the key (see [Encryption at rest](#encryption-at-rest)).

- **Saved chat history:** conversations and messages are stored by the retriever in its own SQLite database and loaded in pages, so long histories stay fast. Users and sessions live in the orchestrator's SQLite database.

- **Search failures do not break chat:** if Qdrant is down, the answer is still written from the chat history, just without the extra related messages.

- **Per-user rate limit:** each user may send 10 messages per 60 seconds (across all their tabs). Over the limit, the app shows a countdown and pauses sending.

- **Login and API protection:** per IP address, at most 10 login attempts per 15 minutes, 5 sign-ups per hour and 300 API requests per minute. Failed logins are limited per email and address (5 per 15 minutes) and per email overall (50). Each user also has a daily message limit and a limit on changes that cost an AI call, because the AI quotas are shared. Request bodies other than uploads are limited to 64 KB.

- **Clean chat list:** a "New chat" that never got a message leaves the list when you open another chat, and pressing "New chat" again reuses it.

- **Connection heartbeat:** the browser pings the server every 25 seconds. A dead connection is detected within about 10 seconds and the app reconnects automatically.

- **Live chat screen:** typing indicator, connection status, automatic reconnect, retry for failed messages, and the related past messages shown as context under each answer.

- **Ask about your documents:** upload a PDF, DOCX, TXT or Markdown file or a picture (PNG, JPG, WebP), wait until it shows **Ready**, tick it, and ask questions about it. A tick applies to the question you send and then clears from the chat box; tick it again for the next question. Up to 5 documents can be ticked per question, and the answer is written from the best matching parts of them. If you tick nothing, the app searches all your ready documents instead (with a stricter relevance check) and tells the AI which documents you have.

- **Pictures are understood:** the app reads the words in a picture and can describe what it shows. This also works for pictures inside PDF and Word files (see [Pictures](#pictures)).

- **Web search with sources:** off until you switch it on. Answers show numbered links to the pages they used (see [Web search](#web-search)).

- **Better table reading:** tables with or without borders are read, also from scanned pages.

- **Library:** one page for all your uploads, where you can search, filter, open, upload and delete them.

- **Attachments shown on your question:** the documents you sent with a question appear as file chips above your message, and stay there after a reload.

- **Fair share for several documents:** when several short documents are given in full, their parts are taken in turn from each document, so the first one cannot fill the whole prompt.

- **Better ranking:** the hybrid search (meaning + keywords) finds candidates, then a local cross-encoder re-orders them by how well each one answers the question (see [How search works](#how-search-works)).

- **A second search when nothing is found:** if the documents give no matching part, the app searches once more with the other wording of the question (and, for the whole library, a looser cutoff). If that also finds nothing, the answer says it could not find related information instead of guessing.

- **Short documents are never missed:** a document (or a selection of documents) that is only 4 parts long or less is given to the AI in full, so a short file is not dropped by the relevance check.

- **Sources under each answer:** the **Sources** panel lists the document parts (file name and part number) and the older chat messages the answer used. Sources are saved with the answer, so they are still there when the chat is loaded again.

- **Notifications:** a small message (toast) appears when an uploaded document finishes processing or fails. A failure stays on screen longer.

- **A separate ingestion service:** reading, splitting, embedding and storing a document is done by its own service and a background worker, so uploads do not slow down the chat. Document text and file names are encrypted, and every document belongs to one user.

- **Services must prove who they are:** the orchestrator sends a shared token to the retriever and to the ingestion service, and both refuse to start without one. TLS (and mutual TLS for the retriever) can be switched on with a few settings (see [Securing the service links](#securing-the-service-links)).

- **Traceable logs:** every log line shows the service and a request id that follows a question from the orchestrator into the retriever (see [Logging](#logging)).

- **Continuous integration:** GitHub Actions lints, tests and builds the frontend and runs the orchestrator, retriever, ingestion and shared-package tests on every pull request and on pushes to `dev`, `main` and `langraph-implement` (see [Tests](#tests)).

- **One command start (Windows):** `run-all.ps1` starts Qdrant, the retriever, the ingestion API, the ingestion worker, the orchestrator and the frontend.

- **Automated tests:** orchestrator, retriever, ingestion, shared-package and frontend suites; each one prints its own test count (see [Tests](#tests)).

- **Spaces:** group documents, chats, lists and journal entries under a name such as "Semester exams". A chat in a space searches only that space (see [Spaces](#spaces)).

- **Study mode:** on the **Study** page (`/study`) tick up to 5 of your documents (or upload one there), ask your own questions about them, and make flashcards, a multiple-choice quiz or a study guide from them. Answers come from your notes only, unless you ask for a part from the web or from the AI, which always stands in its own labelled box. You grade each card Again, Good or Easy; plain code (not the AI) decides when it comes back. See [Study mode](#study-mode).

## How it works (in plain words)

1. You sign up or log in. The backend gives your browser a **session cookie** that proves who you are.

2. Your chats and their latest messages are loaded from the server (older ones load when you ask for them).

3. You type a message. It travels over a WebSocket to the **orchestrator**, which checks your session and the rate limit.

4. The orchestrator passes the question to the **retriever**, which searches the **older messages of all your chats** (or, for a chat in a [space](#spaces), of that space's chats) for ones related to what you just asked.

5. Your question, the recent history and those related messages are sent to an AI model.

6. The AI's reply is streamed back as it is written.

7. Both your message and the AI's reply are encrypted and saved, so they can be found next time.

"Related" means related by **meaning**, not just matching words. A question about your "temperature" can find an old message that said "I had a fever".

chat turn:

<img width="890" height="807" alt="image" src="https://github.com/user-attachments/assets/35da0b7a-a19e-4960-9435-87b9996daf02" />





## Architecture

The **retriever** (folder `backend/retriever`, also called the chat service) is the part that owns the conversation: it has its own SQLite database, calls the LLM, searches Qdrant and holds the encryption key. The orchestrator never touches any of those.

<img width="1144" height="812" alt="image" src="https://github.com/user-attachments/assets/496c3973-13eb-42b3-b03e-384e683acd8f" />





### Documents and the ingestion service

Uploaded documents are handled by a separate **ingestion service** (folder `backend/ingestion`). It has an **API** process (accepts the file, checks it, answers at once) and a **worker** process (reads, splits, embeds, encrypts and stores the document). The retriever only **reads** the stored document chunks, to answer questions. Qdrant is the only link between the two; the retriever and the ingestion service never call each other.

```text
Browser (React) ──REST + WebSocket (session cookie)──► Orchestrator
                    login, sessions, rate limits, user_id from SESSION only,
                    upload checks (size, type), no document storage

  ① chat + user_id + document_ids (gRPC, existing channel) ──► Retriever
  ② upload / list / status / delete + user_id (gRPC, token) ──► Ingestion service

Retriever  (chat service, owns chat.db)
  history · memory search · DOCUMENT search (read only) · LLM · answer + sources
  ③ HTTPS ──► Groq
  ④ READ, filtered by user_id (+ document_id, status=ready for answers) ──► Qdrant

Ingestion service (owns ingest.db: one `documents` table, job state = its status and stage)
  API process:    accepts the file, checks it, writes a job row, returns at once
  Worker process: parse ► chunk ► embed ► encrypt ► upsert ► set status=ready LAST
  ⑤ WRITE (upsert, set_payload, delete) ──► Qdrant

Qdrant
  chat_messages_v3     retriever reads and writes
  document_chunks_v3   ingestion writes, retriever reads only
```

- **Upload:** Browser ► Orchestrator (checks, user id) ► Ingestion API (`pending`) ► Worker (`processing`) ► Qdrant ► `ready`. The browser lists its documents every 2 seconds while any is `pending` or `processing`, and shows a toast when one finishes or fails.

- **Ask:** Browser ► Orchestrator (user id, `document_ids`) ► Retriever ► owner and ready check ► filtered Qdrant search plus chat memory ► Groq ► streamed answer with sources. With no `document_ids`, the search covers all the user's ready documents.

- **Delete:** Browser ► Orchestrator ► Ingestion ► chunks removed from Qdrant, then the row from `ingest.db`.

- **Status:** Browser ► Orchestrator ► Ingestion (`ingest.db`).

New files for this feature: `orchestrator/documents.py` and `ingest_client.py`, `retriever/doc_retrieval.py`, `frontend/src/components/DocumentPanel.tsx`, `toasts.tsx` and `hooks/useDocuments.ts`. The shared code (encryption, service token, text cleaning, embeddings, logging) lives in `backend/shared_common` (package `common`).

### What each part does

| Part | Job |
|---|---|
| **Frontend** | The login and chat screens. Loads chats and messages from the REST API, sends your message, shows the streamed reply, and keeps the connection alive with a heartbeat. The server is the source of truth: the browser only remembers which chat was open and which chats you removed from your list. The login itself is an HttpOnly cookie that JavaScript cannot read. |
| **Orchestrator** | The front door. Handles sign up, login and sessions, checks the WebSocket's origin and cookie, applies the rate limit, and sends each question to the retriever. It relays what comes back (related messages, tokens, the final answer) to the browser and serves paginated history by asking the retriever. It no longer saves messages or calls the AI itself. |
| **SQLite, orchestrator** (`chat.db`) | Stores users and sessions only. Lives inside `backend/orchestrator`. |
| **Retriever** (chat service, folder `backend/retriever`) | The part that owns the conversation. For each question it checks that the chat belongs to the user, loads the recent history, searches related older messages, calls the AI, streams the answer, and saves both messages. It also converts messages into searchable vectors and is the only service that talks to Groq and the message database (the ingestion service also writes document chunks to Qdrant; the retriever only reads them). It holds the encryption key. |
| **SQLite, retriever** (`chat.db`) | Stores conversations and messages (text and titles encrypted). Lives inside `backend/retriever`. |
| **Qdrant** | The database that stores the message vectors and supports similarity search. The message text kept next to each vector is encrypted. |
| **Groq LLM** | The AI model (`openai/gpt-oss-120b`) that writes the reply. It is called only by the retriever. |

### Rules the design follows

- Frontend ↔ Orchestrator: REST and WebSocket. Both need a valid session cookie. The WebSocket and every REST request that changes data also check the Origin header against `CORS_ORIGINS`.

- Orchestrator ↔ Retriever: gRPC (the contract is in `backend/proto/chat.proto`). A question is **one server-streaming call**; history is two plain request/response calls. Every call carries the shared `CHAT_SERVICE_TOKEN`, and the channel can use TLS.

- Retriever ↔ Groq: HTTPS, with the answer streamed back token by token.

- Retriever ↔ Qdrant: database connection. Chat messages are read and written; document chunks are **read only** (the retriever has no write path to them).

- Orchestrator ↔ Ingestion: gRPC (the contract is in `backend/proto/ingest.proto`; the file is uploaded as a stream) with a shared service token (`INGEST_SERVICE_TOKEN`) and an `x-user-id` entry in the call metadata. The user id is the session's, never the browser's, and the ingestion service trusts it, so **keep port 8100 on an internal network** (or use TLS).

- Ingestion ↔ Qdrant: writes the document chunks (`document_chunks_v3`). The retriever and the ingestion service never call each other.

- A document id that does not exist and one that belongs to another user give the same "not found" answer.

- The orchestrator never talks to Qdrant, Groq or the message database directly.

- The user's id comes from the session, never from what the browser sends. The orchestrator passes it to the retriever, which trusts it, so **keep gRPC port 50051 on an internal network** and never expose it publicly. The token and TLS are extra layers, not a replacement for that.

- Only the retriever can read the stored messages: the encryption key is in its environment and nowhere else.

### REST API

All routes are under `/api`. Everything except `health`, `signup` and `login` needs the session cookie (otherwise `401`).

| Route | Purpose |
|---|---|
| `GET /health` | Health check |
| `POST /signup`, `POST /login` | Create an account / log in (sets the `session_id` cookie) |
| `POST /logout` | Deletes the session on the server |
| `GET /me` | Who is logged in |
| `GET /conversations?limit=&cursor=` | The user's chats, most recently active first |
| `GET /conversations/{id}/messages?limit=&cursor=` | One chat's messages, newest page first |
| `POST /documents` | Upload one document (multipart field `file`; `.pdf`, `.docx`, `.txt`, `.md`, `.png`, `.jpg`, `.jpeg`, `.webp`; up to `MAX_UPLOAD_MB`). `202` for a new document, `200` if the same file was uploaded before |
| `GET /documents` | The user's documents with their status |
| `GET /documents/{id}` | One document's status |
| `DELETE /documents/{id}` | Delete the document and its chunks (`204`) |
| `POST /conversations/{id}/continue` | Start a new chat from a summary of this one (`200 {conversation_id, title}`); asking again returns the same chat; `404` for another user's chat, `503` if the summary could not be made (nothing is created) |
| `DELETE /conversations/{id}` | Delete a chat for good: messages, saved sources, search entries, its summary and the facts (and pending proposals) taken only from it (`204`) |
| `PUT /conversations/{id}/messages/{message_id}/forgotten` | Forget a question and its answer, or remember them again (`{"forgotten": true/false}`) |
| `GET /memories?limit=&cursor=`, `POST /memories/search` | The user's questions from all chats, or those related to a text |
| `GET /facts` | `{"items": [...facts], "proposals": [...waiting for approval]}` |
| `POST /facts`, `PUT /facts/{id}`, `DELETE /facts/{id}`, `DELETE /facts` | Add, edit, delete one, delete all (a fact is at most 300 characters; at most 200 per user) |
| `POST /facts/proposals/{thread_id}` | Approve, reword or reject proposed facts: `{"decisions": [{"index": 0, "approve": true, "text": "optional new wording"}]}`. Items left out are rejected. Returns `{"remembered": [...]}`. `404` if it was already decided, or belongs to someone else |

The two history routes are answered by the retriever; the orchestrator checks the session and forwards the request.

Each assistant message in the messages route also has `results`: the sources (document parts and older messages) that answer was written with, in the same shape as the live `done` message. A question has `attachments` (the documents sent with it), and an answer whose facts are still waiting for approval has `proposal`.

**Rate limits.** Login, sign-up and every `/api` route are also limited per IP address, and login per account; over a limit the answer is `429` with a `Retry-After` header (see [Rate limits](#rate-limits)).

**Documents.** The document routes are answered by the ingestion service. The orchestrator first checks the session, the size, the type and an upload rate limit (default 5 per 60 seconds, otherwise `429`). A document id that does not exist and one that belongs to someone else both return `404`. Other answers: `409` (too many documents), `413` (too large), `415` (wrong type or empty), `502` or `503` (the document service is down or refused the request). A document goes `pending`, then `processing`, then `ready`, or ends as `failed` with a short error code.

**Pagination.** Both history routes use cursors, so new messages never shift the pages:

- Reply shape: `{"items": [...], "next_cursor": "..."}`. `next_cursor` is `null` on the last page.

- Pass `next_cursor` back as `cursor` to get the next page. For messages it leads to **older** messages; items inside a page are always oldest first.

- Defaults: 20 chats and 30 messages per page. `limit` must be 1–100 (otherwise `422`). A bad cursor returns `400`.

- A chat that belongs to someone else returns `404`, the same as a chat that does not exist.

- If the retriever is down or too slow, history routes return `503` or `504`.

**Journal** (needs a login; the user is always the session's):

- `GET /api/journal?q=&mode=&from=&to=&limit=` lists entries, newest date first. `mode=keyword` (default) needs every word of `q`; `mode=topic` finds entries by meaning, best match first, and answers 503 when the embedding service is down. Each entry's search vector is stored encrypted in its row (`journal_search.py`; `JOURNAL_MIN_SIMILARITY` 0.64, `JOURNAL_NEAR_BEST` 0.03). Lists of up to 20 carry the full text.
- `GET /api/journal/{id}` opens one; `PUT /api/journal/{id}` creates or changes it (`title`, `content`, `entry_date` as `YYYY-MM-DD`); `DELETE /api/journal/{id}` removes it.
- Title and text are encrypted at rest. At most 1000 entries per user and `JOURNAL_RATE_LIMIT` (120) requests a minute. Entries are written on the Journal page, or offered from a chat: when a message tells about something that happened ("Finished the client proposal yesterday"), the same approval card that offers facts shows a separate "Save to your journal?" group with an editable title, text and date. The model only copies the date words; `journal_dates.py` works out the day in the browser's time zone, and a vague day is shown for the user to check. Nothing is saved until approved. Forgetting or deleting the message removes its entry unless the entry was edited on the Journal page. The chat does not answer questions from the journal yet.

**Tracker records** (needs a login; the user is always the session's):

- `GET /api/records?from=&to=&category=&limit=` lists records, newest first. `GET /api/records/totals?from=&to=&category=` returns the totals per category and unit, added up by the server from the saved records (both dates are required). `GET /api/records/units` lists the units you have used, for suggestions.
- `GET /api/records/lists` returns your lists with their record counts; `POST /api/records/lists` creates one (`name`, `kind` = `spending` or `workout`, and `checklist` for a spending list); `PATCH /api/records/lists/{id}` renames it; `DELETE /api/records/lists/{id}` deletes it with its records (any list, the main one too); `DELETE /api/records/lists/{id}/records` deletes its records and keeps the list. `GET /api/records` and `GET /api/records/totals` take an optional `list_id`. `PUT /api/records/{id}/done` ticks a checklist item as bought or not.
- `PUT /api/records/{id}` creates or changes a record (`amount` as text with up to 2 decimals, `unit`, `category`, `entry_date`, an optional `list_id`, and for a workout list the optional `sets`, `reps`, `weight`, `weight_unit` and `minutes`); the browser makes the `id` (a UUID), so saving twice never adds a second one. `DELETE /api/records/{id}` removes it. Amount, unit and category are encrypted at rest. At most 5000 records per user and `RECORDS_RATE_LIMIT` (120) requests a minute. A reversed date range is `400`; another user's id is `404`.

**Spaces** (needs a login; the user is always the session's):

- `GET /api/spaces` returns `{spaces: [{id, name}]}`, the oldest first. `POST /api/spaces` with `{"name"}` creates one (`201`), `PATCH /api/spaces/{id}` renames it. A name has 1 to 40 characters (`422`) and must be new, ignoring case (`409`, also at the limit of 20 spaces).
- `DELETE /api/spaces/{id}` deletes the space only (`204`): what was in it stays, in no space. `503` means a service could not be reached; the space is still there and the delete can be tried again.
- `PUT /api/conversations/{id}/space`, `/api/documents/{id}/space`, `/api/records/lists/{id}/space` and `/api/journal/{id}/space` with `{"space_id": "<uuid>"}` move one item, `{"space_id": null}` takes it out of its space.
- `?space_id=` on `GET /api/conversations`, `/api/documents`, `/api/records/lists`, `/api/journal` and `/api/journal/days` returns only that space's items. `POST /api/documents?space_id=`, and `space_id` in the body of a new list or journal entry, make it in that space. An item that exists keeps its own.
- A space that does not exist and one that belongs to someone else are both `404`. `SPACES_RATE_LIMIT` (60) requests a minute for the `/api/spaces` routes.

**Study cards** (needs a login; the user is always the session's; `today` is the browser's calendar day, `YYYY-MM-DD`):

- `GET /api/study/cards/due?today=&limit=` returns the cards due on or before `today` (most overdue first, `limit` 1 to 50) and the counts `{total, due, new, reviewed_today}`. `GET /api/study/counts?today=` returns only the counts.
- `POST /api/study/cards/{id}/review` with `{"grade": "again" | "good" | "easy", "today": ...}` moves the card on and returns it. Any other grade is `422`.
- `GET /api/study/cards` lists the newest cards, `?document_id=` those of one document. `POST /api/study/cards` with `{"question", "answer", "topic", "origin": "own" | "web" | "ai", "today"}` saves a card the user wrote or kept from an answer and returns `{saved: 1 | 0}` (0: it was already there; `409`: the cards are full). `PUT /api/study/cards/{id}` with `{"question", "answer", "topic"}` edits one, `DELETE` removes it.
- `POST /api/study/generate` with `{"document_ids": [1 to 5], "count": 1 to 20, "today": ...}` makes flashcards and returns `{saved, skipped, document_names}`. It asks the model up to 5 times, so it has its own limit (`STUDY_GENERATE_RATE_LIMIT`, 10 an hour, shared with the two calls below).
- `POST /api/study/quiz` with `{"document_ids": [1 to 5], "count": 1 to 20, "kind": "choice" (default), "blank" or "short"}` returns `{questions: [{topic, question, options, correct, reason, passage, document_name, page, answer, points}]}` (`correct` is the place of the right option, from 0). `POST /api/study/guide` with `{"document_ids": [1 to 5]}` returns `{guide, sources, document_names, partial}` (`partial`: some of the notes were not read, or most points did not pass the checks). Neither saves anything.
- `POST /api/study/quiz/mark` with `{"question", "points": [1 to 4], "answer"}` returns `{there: [places of the points, from 0]}`; 503 when it could not be marked. Nothing is saved.
- `POST /api/study/feedback` with `{"kind": "card" | "answer", "id": uuid, "rating": "up" | "down" | "", "reason": ""}` saves, changes or (with `""`) takes back a rating. Fixed words only; an unknown field is refused.
- `POST /api/study/ask` with `{"question", "document_ids": [1 to 5], "extra": "" | "web" | "ai", "only_extra": false, "earlier": [{"question", "answer"}]}` answers from those documents and returns `{covered, answer, sources, extra, extra_kind, extra_sources}`. `covered` is false when the notes do not answer it. `extra` is text from outside the notes, only when asked for. Nothing is saved. `409`: a document is still being prepared. `STUDY_ASK_RATE_LIMIT` (20 a minute); each question also counts as one of the day's chat messages.
- Another user's card or document is `404`; an id that is not a UUID is `404` without asking any service. `STUDY_RATE_LIMIT` (120) requests a minute for everything else.

### How login works

- `POST /api/signup` and `POST /api/login` create a session and set it in an **HttpOnly cookie** named `session_id`. No token is returned in the response body. Passwords are stored hashed (argon2).

- The cookie holds a random value. Only its SHA-256 hash is stored in the `sessions` table, so a leaked database cannot be used to log in.

- A session lasts `SESSION_MINUTES` (default **12**) and restarts every time you send a chat message. The cookie itself lives 7 days, but the real limit is the database.

- The frontend connects to `/ws/chat` (no token in the URL; the browser sends the cookie by itself).

- Cookies are sent between the page and the API only if both use the same host. Open the app as `localhost` **or** `127.0.0.1`, not a mix of both.

### WebSocket messages

Messages are JSON.

| Direction | Message | Meaning |
|---|---|---|
| Browser → server | `{"query": "...", "conversation_id": "..."}` | Ask a question |
| Browser → server | `{"query": "...", "conversation_id": "...", "document_ids": ["<uuid>", "..."]}` | Ask a question and also search these documents (at most 5, all must be `ready`) |
| Browser → server | `{"query": "...", "conversation_id": "...", "user_message_id": "<uuid>", "regenerate": true}` | Edit or regenerate: `user_message_id` is the id the browser gave the question. If the chat already has it, that message and everything after it are replaced. `regenerate` asks for a new answer to the same question |
| Browser → server | `{"query": "...", "conversation_id": "...", "space_id": "<uuid>"}` | Make a **new** chat in this space. Ignored for a chat that exists: it uses its own space |
| Browser → server | `{"query": "...", "conversation_id": "...", "temporary": true}` | Ask in a temporary chat: nothing is saved. Only `true` or `false` is accepted |
| Browser → server | `{"type": "cancel", "conversation_id": "..."}` | Stop the answer being written in that chat |
| Browser → server | `{"type": "ping"}` | Heartbeat |
| Server → browser | `{"type": "pong"}` | Heartbeat reply |
| Server → browser | `{"type": "token", "content": "...", "conversation_id": "..."}` | One piece of the answer |
| Server → browser | `{"type": "done", "answer": "...", "results": [...], "cancelled": false, "conversation_id": "...", "user_message_id": "...", "assistant_message_id": "..."}` | The answer is complete (`cancelled: true` if you stopped it; `answer` then holds what was written so far). Sent as soon as the answer is complete; the chat is then free for the next question |
| Server → browser | `{"type": "facts_proposed", "conversation_id": "...", "proposal": {"thread_id": "...", "assistant_message_id": "...", "items": [{"index": 0, "op": "add", "text": "...", "previous": ""}]}}` | Optional, a few seconds after `done`: facts to approve. Answer it with `POST /api/facts/proposals/{thread_id}` |
| Server → browser | `{"error": "...", "conversation_id": "..."}` | Something went wrong |
| Server → browser | `{"error": "...", "conversation_id": "...", "retry_after": 7}` | Rate limit reached; wait `retry_after` seconds |

**Close codes**

| Code | Sent by | Meaning | Frontend reaction |
|---|---|---|---|
| `4401` | server | No valid session (missing, expired, logged out) | Log the user out |
| `4403` | server | Website is not in `CORS_ORIGINS` | Stop retrying |
| `4429` | server | Too many connections or heartbeats | Reconnect after 30 seconds |
| `4001` | browser | No pong within 10 seconds | Reconnect with backoff |

**Rules**

- **Documents:** `document_ids` is optional. Leave it out and all the user's ready documents are searched. A bad list gives `Invalid document id.`. A document that is still being processed gives `A selected document is still being processed. Try again in a moment.` and nothing is saved. A missing document, or one that belongs to someone else, gives `A selected document was not found.` In the `results` of an answer, a document part has `document_id`, `filename` and `chunk_index` (and sometimes `section_title` and `page`); an older chat message has `role` and `timestamp` instead.

- One answer at a time **per chat**, and at most 3 chats answering at once per user, over all connections. Extra messages are refused with an error. The server keeps reading while it answers, which is how `cancel` gets through. Cancelling closes the gRPC call, and the retriever saves the part of the answer written so far.

- **Heartbeat:** a ping checks that the session is still valid (an expired login is closed with `4401`), but it does **not** extend the session and does **not** count toward the rate limit. Only real chat messages count as activity.

- **Rate limit:** a sliding window per user (default 10 messages per 60 seconds), checked before any database or AI work. Blocked attempts are not counted. The counters live in the server's memory and, with `REDIS_URL`, in Redis too, so several orchestrators count together.

### How the retriever link works (gRPC)

The retriever runs two gRPC services on port 50051 (`backend/proto/chat.proto`):

| Service | Call | Kind |
|---|---|---|
| `ChatService` | `Chat` | One request, a **stream of events** back |
| `HistoryService` | `ListConversations`, `ListMessages` | Plain request / response |

**One question = one call.** The orchestrator sends `user_id`, `conversation_id` and `query` (and, when relevant, `document_ids`, `user_message_id` and `regenerate`), and receives events in this order:

1. `Context`: once, after the search, before the first token (the related older messages and document excerpts).

2. `Token`: many, one per piece of the answer.

3. `Done`: once, last (ids of the saved messages and the full answer).

There is no shared stream between users any more, so a slow answer never holds up another. The stop button cancels the call. Every call carries the service token and a request id as gRPC metadata.

**Inside the retriever** (the `turn` package), each question runs these steps:

1. Check the chat exists and belongs to this user (it is created on the first message).

2. Load the latest messages of the chat as history, before the new question is saved.

3. Search related older messages. Ones already in the history are dropped so nothing is sent twice.

4. Search the documents: the ones the user chose, or all their ready documents if none were chosen (see [Searching documents](#searching-documents)). If none were chosen, the model is also told the names of the user's documents.

5. Save the question, then index it in Qdrant in the background. It is saved **after** the search, so a question cannot find itself.

6. Stream the answer from Groq, in the tone chosen for the message. The tone is judged by a separate model call (`assess_care`) that runs at the same time as the two searches; if it fails, the answer is written as normal.

7. Save the answer, then index it in the background.

**What this means in practice**

- If the search fails (for example Qdrant is down), the answer is written from the chat history alone and the error is logged. A failing document search does the same: the chat still answers.

- `done` is sent as soon as the answer is saved in SQLite. Indexing in Qdrant may still be running, but the next question already sees the answer through the history.

- If the model call fails, nothing half-written is saved. If you press stop (or close the browser), the partial answer is saved.

- Embedding and search work is capped at 4 jobs at a time.

**Errors** become gRPC status codes, which the orchestrator turns into WebSocket errors or HTTP codes: `NOT_FOUND` (chat of someone else, shown as `404`), `INVALID_ARGUMENT` (bad cursor, `400`), `RESOURCE_EXHAUSTED` (model busy), `DEADLINE_EXCEEDED` (model too slow, `504`), `UNAVAILABLE` (model or service unreachable, `503`) and `INTERNAL`.

### How search works

Each saved message is turned into two kinds of vectors:

- **Dense** (`gemini-embedding-2` over the Google Gemini API, 768 numbers): captures **meaning**. The text is sent to Google readable. On the free tier Google may use it to improve its products and people may review it, so use a paid (billing enabled) key for real personal or sensitive data.

- **Sparse** (`Qdrant/bm25`): captures **keywords**.

A search runs both and merges the two ranked lists with **Reciprocal Rank Fusion (RRF)**. This is called hybrid search. Chat results are filtered by `user_id`, so a user searches all of their own chats and nobody else's. Matches whose dense similarity is below a threshold (default 0.5, set with `RETRIEVAL_MIN_SIMILARITY`) are dropped, so unrelated messages are kept away from the AI. The default has not been tuned for this model yet: compare the `Retrieval:` log lines with real questions and adjust it.

The vectors are always made from the plain text, **before** the text is encrypted for storage.

#### Searching documents

Document chunks are searched the same hybrid way, but always filtered by the user id, the document ids (when chosen) and `status = ready`. What differs is how strict the relevance check is:

| Situation | What the AI gets |
|---|---|
| **Documents ticked, 4 parts or less in total** | All the parts, in reading order. There is nothing to rank, so no relevance check is applied (`RETRIEVAL_SMALL_SELECTION_CHUNKS`). |
| **Documents ticked, asking about the whole document** ("summarize", "overview", "key points", "what is this about") | Every part, in reading order, up to about 30 pages per document (`DOC_SUMMARY_MAX_PAGES`). If it fits the prompt (`DOC_BUDGET_CHARS`, labels included) it is given as it is; otherwise the parts are summarized group by group (`DOC_SUMMARY_GROUP_CHARS`, one model call per group) and the AI gets those summaries, labelled with their pages. Every part gets an equal share of the prompt, so the end of a document is never dropped. A longer document's answer says only the first pages were read. One question starts at most `DOC_SUMMARY_MAX_CALLS` summary calls (12), shared between its documents, and waits at most `DOC_SUMMARY_WAIT_SECONDS` (45): unfinished summaries continue in the background, the answer says it is partial, and asking again uses them. Summaries are kept in memory (cleared on restart, never on disk). If a call fails, the others are cancelled and the normal search below is used. (`doc_summary.py`) |
| **Documents ticked, more parts** | The best 6 parts. Only parts that point away from the question (dense similarity below 0.2, `RETRIEVAL_SELECTED_MIN_SIMILARITY`) are dropped. The user chose the scope, so a weak match is still allowed. |
| **Nothing ticked** | The best parts of **all** the user's ready documents, with the normal 0.5 threshold, so a question no document covers finds nothing. The AI is also given the names of the documents (at most `MAX_AVAILABLE_DOCUMENTS`). |

On top of that:

- When several documents are searched, one document may fill at most 4 of the 6 places, so a question several documents touch is not answered from only one. Unused places are given back.

- The parts right before and after the 2 best hits are added as extra context, because an answer often runs over a part border. They come last, so they are the first to be cut when the prompt is full.

- The excerpts are cleaned so a document cannot close the prompt block it sits in, and the total size of the excerpts is capped (`DOC_BUDGET_CHARS`).

- The retriever never writes to the document collection.

- **Reranking (cross-encoder).** The hybrid search above is a bi-encoder: the question and each text are embedded separately. Its candidates are then re-ordered by a cross-encoder (`backend/retriever/rerank.py`), which reads the question and each text together, and the best ones are kept. A document excerpt is scored twice in one call, alone and with the first 200 characters of its document in front, and the mean counts: "the warranty is 2 years" does not say of which product. This applies to past messages and document excerpts. Two providers: with `COHERE_API_KEY` set, Cohere's Rerank API (`rerank-v4.0-fast`, multilingual; uses no memory on the server, but the question and candidate texts are sent to Cohere); without it, a local model (`Xenova/ms-marco-MiniLM-L-6-v2` through fastembed; about 150 MB of memory, no text sent out). If reranking fails, times out (`RERANK_TIMEOUT_SECONDS`, default 3) or hits Cohere's rate limit, the hybrid order is kept, and after a rate limit Cohere is not called again until it allows. Settings: `RERANK_ENABLED` (default `true`), `RERANK_PROVIDER` (`cohere` or `local`), `RERANK_MODEL`, `RERANK_MAX_CHARS` (default `2000`). On Render set `COHERE_API_KEY`: the local model is not in the image.

## The chat turn (LangGraph node map)

Every question runs through one LangGraph graph in the retriever. The nodes are in the `backend/retriever/turn/` package, and the wiring is in `backend/retriever/turn_graph.py`.

The nodes are grouped by part of the turn. This replaced the single 1,700-line `turn.py`; the graph, its steps and its behaviour are unchanged.

| Module (`turn/…`) | Nodes | Also holds |
|---|---|---|
| `guard.py` | `check_input`, `refuse` | refusal and safety texts |
| `replay.py` | `check_replay`, `replay` | answer ids for idempotency |
| `tracker.py` | `read_tracker`, `answer_tracker` | reading records, totals and corrections (with `tracker_parse.py`) |
| `memory.py` | `cut_old`, `load_history` | indexing messages, memory search, forget / remember |
| `rewrite.py` | `rewrite_question` | |
| `planning.py` | `split_question`, `retrieve_part`, `merge_parts` | sub-questions, `route_parts` (one `Send` per part) |
| `search.py` | `plan_search`, `retrieve_chat`, `review_search`, `retry_search` | document checks, embedding the question |
| `care.py` | `assess_care` | risk phrases, helpline text |
| `online.py` | `search_web` | choosing the search query, search limits |
| `answer.py` | `emit_context`, `save_question`, `generate` | token sending, saving the answer |
| `approval.py` | `propose_facts`, `approve_facts`, `save_facts` | |
| `run.py` | (runs the graph) | `run_turn`, `resolve_facts` |
| `shared.py`, `jobs.py` | | state, events, errors; background tasks and the one-turn-per-question lock |

```mermaid
flowchart TD
    START([START]) --> check_input

    check_input -->|refuse| refuse --> E1([END])
    check_input -->|continue| check_replay
    check_replay -->|replay| replay --> E2([END])
    check_replay -->|fresh| cut_old

    cut_old -->|journal| answer_journal
    cut_old -->|chat| read_tracker
    read_tracker -->|journal| answer_journal
    read_tracker -->|tracker| answer_tracker
    read_tracker -->|chat| load_history
    answer_journal --> E3([END])
    answer_tracker -->|end| E4([END])
    answer_tracker -->|approve| approve_facts

    load_history --> rewrite_question --> split_question --> plan_search

    plan_search --> retrieve_chat
    plan_search --> retrieve_part["retrieve_part × N (Send)"]
    plan_search --> assess_care
    retrieve_part --> merge_parts

    retrieve_chat --> review_search
    merge_parts --> review_search
    assess_care --> review_search

    review_search -->|no excerpts, once| retry_search --> search_web
    review_search -->|ok| search_web
    search_web --> emit_context --> save_question --> generate --> propose_facts

    propose_facts -->|none| E5([END])
    propose_facts -->|some| approve_facts["approve_facts (pauses: interrupt)"]
    approve_facts --> save_facts --> E6([END])

    classDef guard fill:#fde9e8,stroke:#c0392b,color:#1d2939
    classDef memory fill:#e8f1fc,stroke:#257de0,color:#1d2939
    classDef tracker fill:#eaeef3,stroke:#51647a,color:#1d2939
    classDef planning fill:#eeeafc,stroke:#6a4ce2,color:#1d2939
    classDef search fill:#def5ee,stroke:#00967a,color:#1d2939
    classDef care fill:#fde8f1,stroke:#d4437f,color:#1d2939
    classDef online fill:#fdecdf,stroke:#d9601f,color:#1d2939
    classDef answer fill:#e3f4e5,stroke:#2a8a38,color:#1d2939
    classDef approval fill:#fdf3d9,stroke:#b87a00,color:#1d2939
    classDef term fill:#1d2939,stroke:#1d2939,color:#ffffff

    class check_input,refuse guard
    class check_replay,replay,cut_old,load_history memory
    class read_tracker,answer_tracker,answer_journal tracker
    class rewrite_question,split_question,retrieve_part,merge_parts planning
    class plan_search,retrieve_chat,review_search,retry_search search
    class assess_care care
    class search_web online
    class emit_context,save_question,generate answer
    class propose_facts,approve_facts,save_facts approval
    class START,E1,E2,E3,E4,E5,E6 term
```

| Node | What it does |
|---|---|
| `check_input` | Looks for prompt-injection phrases in the question. If it finds one, the turn goes to `refuse`, which sends a fixed reply. |
| `check_replay` | Uses the browser's message id as the idempotency key. If this question was already answered, `replay` sends the saved answer instead of asking the model again. |
| `cut_old` | Edit, regenerate and retry: deletes the old question and everything after it. |
| `read_tracker` | Decides, by code, whether the message is for the number trackers: a record to log ("Spent 450 on lunch"), a correction ("Sorry, it was 350") or a total question. Most messages are not, and cost nothing. Only a short message with a number makes one low-cost model call that copies the amount, unit, category and day words out of it. |
| `answer_tracker` | Writes a fixed-text reply (never model text): a total added up from the saved records, one short question for a missing detail, or "here is what I will save". For a record or a correction it proposes an approval card; nothing is saved until the user approves. |
| `load_history` | Loads this chat's summary of older turns and its recent messages. |
| `rewrite_question` | Rewrites a follow-up into a standalone search query (LLM call 1). |
| `plan_search` | Lists the user's documents if none were chosen, and embeds the query once. |
| `retrieve_chat` | Searches past messages from all chats (hybrid search, then reranked by a cross-encoder), plus related facts about the user. Runs in parallel with the next two. |
| `split_question` | Splits a multi-part question (for example "compare X in these two documents") into up to 4 sub-questions, each tied to one document. It asks the model only when the question looks multi-part and at least two documents are in scope; otherwise there is no extra call and one part. Any failure also means one part. |
| `retrieve_part` | Runs once per part, at the same time. Finds excerpts from the part's document, or from the whole library (hybrid search, then reranked by a cross-encoder). A failing part finds nothing; the chat goes on. |
| `merge_parts` | Joins the parts: best excerpt of each part first, a chunk found twice once. Parts that found nothing are named in the prompt so the answer says so. |
| `assess_care` | Picks the tone: `normal`, `sensitive`, `grief` or `risk` (LLM call 2). |
| `review_search` | Waits for the three parallel steps. If documents were searched and nothing was found, it sends the flow to `retry_search`. |
| `retry_search` | Searches the documents **once more**, using the other wording of the question (the original words if the rewrite found nothing). In library mode it also uses a looser cutoff (`RETRY_MIN_SIMILARITY`, default 0.35). If that also finds nothing, the answer says it could not find related information instead of guessing. |
| `search_web` | Searches the web, only when the message asks for it and the question may leave the app. |
| `emit_context` | Sends the sources to the browser before the answer starts. |
| `save_question` | Saves the question. It runs after the searches, so a question can't find itself. |
| `generate` | Streams the answer and saves it; a stopped answer is kept (LLM call 3). It also starts the background chat summary. |
| `propose_facts` | After the answer, asks which facts the question suggests about the user (LLM call 4). **Nothing is saved here.** |
| `approve_facts` | **Pauses the graph** (LangGraph `interrupt()`). The browser shows an approval card, and the user approves, rewords or rejects each fact. |
| `save_facts` | Runs when the graph resumes: saves only the approved facts. |

**How the pause works.** The graph uses a checkpointer (`backend/retriever/graph_store.py`) with `durability="exit"`, so it writes once, when a run pauses or ends, never per node or per token. Each question runs on its own new thread. A paused thread is stored as one encrypted row in `graph_threads`, so it survives restarts. Any other thread is deleted when it finishes. The user's decision reaches `HistoryService.ResolveFactProposal` through `POST /api/facts/proposals/{thread_id}`, which resumes the graph with `Command(resume=...)`. Forgetting or deleting the question, or deleting the chat, removes its proposal and its paused thread.

## Download my data

On the Account page, "Download my data" gives one ZIP file with everything the user has: chats, remembered facts, journal, tracker, study cards, spaces, document list and the original files that were kept. It asks for the password again and works twice a day. The file is made while it is sent and never written to the server's disk. If part of the data cannot be read, a file `MISSING.txt` in the ZIP says which. Passwords, login keys and the search index are not in it.

## Temporary chat

A chat that is saved nowhere (page **Temporary chat**). It reads no other chat, memory, tracker or journal entry, and does not search the web; only documents you tick are used. No message, title, summary, fact or search point is written. What was said is kept in the memory of the page and, so follow-up questions work, of the retriever. The server forgets it when you leave the page, or an hour after the last message when the connection was lost. A restart of the retriever ends it too. The daily message limits count it like any other question. To get a reply, the messages and parts of the ticked documents are still sent to the outside AI services.

## Delete my account

On the Account page, "Delete my account" asks for the password and the typed word DELETE. From that moment the account cannot be used, its name and address are removed and its devices are logged out. In the background the ingestion service, the retriever and the records service then erase the user: search points first, then stored files, then every row. About 15 minutes later they do it once more, for anything that was still being written, and the account's own row goes last. If a service is down, the orchestrator tries again every minute, also after a restart. The only administrator cannot delete their account. Backups made earlier (`backup.ps1`, a database host's own) are not changed: delete them yourself when the data must be gone from there too.

## Signed-in devices and security history

The Account page lists where the account is signed in (browser and system in words, such as "Chrome on Windows", never an address), with buttons to log out one device or all others; an open chat there closes at its next heartbeat. Below it stand the security events of the last 90 days (at most 50): logins on new devices, password changes, devices logged out, a confirmed address. A login on a new device and every password change also send a mail, which holds no link on purpose. A device is recognised by a random HttpOnly cookie (`device_id`, one year, only its hash is stored); it gives no access, and clearing cookies makes a browser "new" again. The browser an account is made in sends no mail; the first login to an account from before this existed does.

## Passwords from data leaks

When a password is chosen (sign-up, change, reset by mail), very common ones are refused, and so are those found in a leak of another website. The lookup asks the free Have I Been Pwned service with the first 5 characters of the password's SHA-1 hash only and compares its answer here, so the service cannot tell which password was meant; nothing about it is logged. If the service does not answer within about 2 seconds the password is accepted. `PWNED_CHECK=false` turns the lookup off.

## Confirming an email address

Off by default. With `EMAIL_VERIFICATION=true` (`backend/orchestrator/.env`) a new account gets a mail with a link that works once, for 24 hours. Until it is opened the account can log in and read, but whatever asks an AI provider is refused with `403`: chat questions, uploads, the study tools, journal summaries, spending types, memory search, facts written by hand, saved journal entries and continued chats. A banner on every page says so and sends a new link. Accounts made before the setting was turned on are not asked. The link is spent by a button on `/verify-email`, not by opening the page, so a mail scanner cannot use it up, and only its hash is stored. Resetting the password by mail confirms the address too. It uses the same SMTP settings as "Forgot password"; without them the link is printed in the terminal in development, and with `APP_ENV=production` the app refuses to start.

## Help answers from Redis (RedisVL)

Questions about using the app itself ("How do I upload a document?") can be answered with text written by us, found by meaning in Redis, with no call to the language model. It is off unless `HELP_CACHE_URL` is set.

**What is in Redis:** the help questions from `backend/retriever/help_answers.py`, and what the orchestrators share (see [Several orchestrators](#several-orchestrators-redis)): counts of the rate limits under keyed hashes, and for 30 seconds the user id of a login that was just checked, under the hash of its session id. Never a text or a direct identifier: no question of a user, no answer of the AI, no embedding of either (a text can partly be worked out from its embedding), no document, journal entry, record, fact, name, email or real session id.

**How that is enforced**

- The chat service signs in as the Redis user `help`, which may search the keys `help:*` and nothing else. Redis itself refuses it every write and every other read, so a mistake in the code cannot store a user's text.
- Redis gives back only the name of an answer; the text comes from the code. Whoever changes Redis cannot put words into the app.
- `HELP_CACHE_URL` is refused when it names the main user, has no password, or is an unencrypted address on another machine.
- Redis listens on this computer only, runs as an ordinary user without privileges on a read-only file system, and keeps no slow log (it would hold what was searched).
- Only a short how-to question that names a part of the app is looked up; one with a number, an address or words about loss or health never is. Chosen documents, web search and **Regenerate** skip it.
- `tests/test_help_cache_redis.py` checks all this against a real Redis started from `docker-compose.yml`, also in CI.

**Turning it on:** set `REDIS_PASSWORD` and `REDIS_HELP_PASSWORD` (another one, letters and digits only) in the `.env` of the project root, and `HELP_CACHE_URL=redis://help:<REDIS_HELP_PASSWORD>@127.0.0.1:6379/0` in `backend/retriever/.env`. `run-all.ps1` then loads the answers; by hand it is `python help_cache.py` in `backend/retriever`, needed again after `help_answers.py` changes. `tune_help.py` measures `HELP_CACHE_MAX_DISTANCE`.

## Rate limits

All limits are sliding windows kept in the orchestrator's memory. With `REDIS_URL` set, the ones longer than a minute, and the shorter ones on what costs an AI call or an upload (chat messages, uploads, summaries, searches, study questions), are counted in Redis too, so a restart does not give them back and several orchestrators count together; a limit is reached when either count says so, and when Redis is down the count in memory goes on alone. Of the limits Redis holds only these counts: every key is a keyed hash (no address, email or user id) and expires with its window. Changing `REDIS_URL` starts the counts again. To run Redis locally, set `REDIS_PASSWORD` in the `.env` of the project root and the same password in `REDIS_URL` (`backend/orchestrator/.env`); `run-all.ps1` then starts it. Over a limit the answer is `429` with a `Retry-After` header and a readable message (the login page shows it).

| Limit | Default | Setting |
|---|---|---|
| Chat messages, per user | 10 per 60 s | `CHAT_RATE_LIMIT_MESSAGES`, `CHAT_RATE_LIMIT_WINDOW_SECONDS` |
| Document uploads, per user | 5 per 60 s | `DOC_UPLOAD_RATE_LIMIT`, `DOC_UPLOAD_RATE_LIMIT_WINDOW_SECONDS` |
| Memory searches, per user | 15 per 60 s | (fixed) |
| Login attempts, per IP | 10 per 15 min | `LOGIN_IP_LIMIT`, `LOGIN_IP_WINDOW_SECONDS` |
| Failed logins, per email and address | 5 per 15 min | `LOGIN_FAILURE_LIMIT`, `LOGIN_FAILURE_WINDOW_SECONDS` |
| Failed logins, per email from all addresses | 50 per 15 min | `LOGIN_ACCOUNT_LIMIT` |
| Fact changes, forget / remember, per user | 30 per 60 s | `AI_WRITE_LIMIT` |
| Tracker requests, per user | 120 per 60 s | `RECORDS_RATE_LIMIT` |
| Space requests, per user | 60 per 60 s | `SPACES_RATE_LIMIT` |
| Requests about recurring expenses, per user | 60 per 60 s | `RECURRING_RATE_LIMIT` |
| Reminder requests, per user | 120 per 60 s | `REMINDERS_RATE_LIMIT` |
| Study page requests, per user | 120 per 60 s | `STUDY_RATE_LIMIT` |
| Making flashcards, quizzes and study guides (together), per user | 10 per hour | `STUDY_GENERATE_RATE_LIMIT` |
| Questions on the Study page, per user | 20 per 60 s | `STUDY_ASK_RATE_LIMIT` |
| Ratings on the Study page, per user | 30 per 60 s | `STUDY_FEEDBACK_RATE_LIMIT` |
| Chat messages, per user per day | 300 per 24 h | `CHAT_DAILY_LIMIT` |
| Everything that asks the AI (chat messages, journal summaries, question sets, continued chats), everyone together per day | 2,000 per 24 h | `GLOBAL_CHAT_DAILY_LIMIT` |
| Password changes (wrong current password), per user | 5 per 15 min | `PASSWORD_CHANGE_LIMIT` |
| "Forgot password" mails, per address | 3 per hour | `FORGOT_EMAIL_LIMIT`, `FORGOT_EMAIL_WINDOW_SECONDS` |
| "Forgot password" requests, per IP | 5 per hour | `FORGOT_IP_LIMIT`, `FORGOT_IP_WINDOW_SECONDS` |
| Tries of a reset link, per IP | 10 per 15 min | `RESET_TRY_LIMIT`, `RESET_TRY_WINDOW_SECONDS` |
| Mails that confirm an address, per account | 3 per hour | `VERIFY_MAIL_LIMIT` |
| Tries of a confirmation link, per IP | 10 per 15 min | `VERIFY_TRY_LIMIT` |
| Device list and security history, per user | 60 per 60 s | `ACCOUNT_RATE_LIMIT` |
| Downloads of one's own data, per user | 2 per 24 h | `EXPORT_DAILY_LIMIT` |
| Request body (not uploads) | 64 KB | `MAX_BODY_BYTES` |
| Open chat connections, per user | 10 | `MAX_SOCKETS_PER_USER` |
| Heartbeats, per user | 120 per 60 s | `PING_RATE_LIMIT` |
| Everything sent over the chat connection, per user | 300 per 60 s | `WS_FRAME_LIMIT` |
| Opening a chat connection, per IP | 120 per 60 s | `WS_CONNECT_LIMIT` |
| Sign-ups, per IP (a refused password or name does not count) | 5 per hour | `SIGNUP_IP_LIMIT`, `SIGNUP_IP_WINDOW_SECONDS` |
| Sign-up forms sent, per IP | 30 per hour | `SIGNUP_TRY_LIMIT` |
| Every `/api` request, per IP | 300 per 60 s | `API_IP_LIMIT`, `API_IP_WINDOW_SECONDS` |

- **The visitor's IP.** With `TRUST_CLOUDFLARE=true` the address comes from Cloudflare's `CF-Connecting-IP` header; otherwise it is the address of the connection. `X-Forwarded-For` is never trusted, because a visitor can put anything in it. Turn `TRUST_CLOUDFLARE` on **only** where Cloudflare is in front and the service cannot be reached around it. Render puts Cloudflare in front of every `*.onrender.com` service, so `render.yaml` turns it on.

- **Failed logins** are counted before the password is checked, so parallel guesses cannot all get through. Five from one address block only that address for that email, so a stranger's wrong guesses do not lock the owner out; 50 from all addresses together block the email. Unknown emails count the same way (so the answer never shows which accounts exist), and a correct password clears the counts. Someone using many addresses can still reach the higher limit.

- `/api/health` and browser preflight (`OPTIONS`) requests are never limited, and the WebSocket has only the chat limit.

### Accounts and administrators

- **Change your password** (`/account`, `POST /api/change-password`): asks for the current password, refuses a common, short or unchanged one, signs out every other device, and keeps this browser signed in.
- **Invite code**: with `SIGNUP_CODE` set, nobody can sign up without that code, and a visitor without it cannot find out which addresses have accounts. `GET /api/signup-options` tells the form whether to ask for one. Empty (the default) means anyone can sign up.
- **Personal invites** (`invites.py`): an administrator types an address on the **Usage** page and gets a link for it (`/signup#invite=...`), shown once. It opens one account, for that address only, within 7 days; the page lists the unused ones and can cancel them. The secret sits after the `#`, so no server log sees it, and the database holds only its hash. With `SIGNUP_INVITE_ONLY=true` nobody can sign up without an invite; leave `SIGNUP_CODE` empty then, or its holders can sign up too.
- **Administrators** are named on the server, never by an e-mail address in a setting: sign up, check the account is yours, then run `python make_admin.py you@example.com` in `backend/orchestrator` (`--remove` takes it back). For a hosted database, run it on your own machine with `DATABASE_URL` set to that database. `ADMIN_EMAILS` is no longer used. Administrators get a **Usage** page (`/usage`): each account's messages today against the limit, open sessions and status, with **Block / Unblock** and **Reset password**. Numbers only: no message, document or journal entry is ever shown, and the answer for anyone else is a 404.
- **Blocking** is a table of its own (`blocked_users`): a blocked account has no session (the website, the chat connection and its heartbeats all refuse it) and cannot log in. You cannot block yourself or another administrator.
- **Reset password** gives a temporary password, shown once in the reply and never logged. The account is signed out, and until its user has chosen a new password only `/api/me` and `/api/change-password` work (the website shows only the password page).
- Every administrator action is one log line with ids only.
- **Forgot your password?** The login page has a "Forgot your password?" link. The user types their e-mail and gets a message that says the same thing for every address (so it cannot be used to find out who has an account). If the address has an account that is not blocked, a mail with a one-time link is sent. Only a hash of the link's secret is stored. It works once, for `RESET_LINK_MINUTES` (30), and a newer request cancels the older link. The secret sits after a `#` in the link (`/reset-password#token=...`), so no server or log ever sees it, and the page removes it from the address bar. Choosing the new password ends every session of the account (and any administrator reset) and does not log the user in. If a mail cannot be sent, the answer to the user is the same and one log line says what kind of error it was, never the address.
- **Sending the mail** uses any SMTP server: set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_SECURITY` (`starttls`, `ssl` or `none`) and `APP_URL` (where the website is) in `backend/orchestrator/.env`. With no `SMTP_HOST`, nothing is sent: in development the link is printed in the orchestrator terminal, and with `APP_ENV=production` only a warning is logged. The calls count as the outside provider `email` on the metrics pages. An administrator can still reset a password from the Usage page.

## Encryption at rest

Messages and chat titles are encrypted by the application before they reach any storage, so someone who copies `chat.db`, a backup or Qdrant's files, but not the key, sees only ciphertext.

```text
  plain text ──► crypto.py (key from CHAT_ENCRYPTION_KEYS) ──► enc:v1:gAAAA...  ──► SQLite / Qdrant
  plain text ◄── crypto.py (same key, retriever only)   ◄── enc:v1:gAAAA...  ◄── SQLite / Qdrant
```

| Item | Detail |
|---|---|
| **Approach** | Application-level encryption. It works with plain SQLite (which has no built-in encryption) and covers Qdrant with the same code. Add disk encryption (for example BitLocker, or an encrypted cloud volume) underneath as a second layer. |
| **Cipher** | Fernet from the `cryptography` package: AES-128-CBC plus an HMAC, so changed or corrupted data is detected. |
| **Encrypted** | `messages.content` and `conversations.title` in SQLite, and the `content` field of each Qdrant payload. Document text and file names are encrypted the same way by the ingestion service. |
| **Not encrypted** | Ids, roles and timestamps (needed for queries), the search vectors themselves (needed for search), and the user names and emails in the orchestrator's database. |
| **Key** | `CHAT_ENCRYPTION_KEYS` in `backend/retriever/.env` (and the same value in `backend/ingestion/.env`). The orchestrator never has it. |
| **How it plugs in** | `crypto.py` provides an `EncryptedText` column type used in `models.py`, so `repository.py` keeps working with plain strings. `qdrant_store.py` encrypts the payload text and `retrieval.py` decrypts it. |
| **Old data** | Values without the `enc:v1:` prefix are treated as old plain text and still readable. `encrypt_existing.py` converts them. |

**Make a key** (once):

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

**Encrypt data you already have** (stop the services first, run from `backend/retriever`):

```powershell
python encrypt_existing.py --qdrant
```

It encrypts the SQLite rows and the Qdrant payloads, then runs a checkpoint and `VACUUM` so old plain text does not stay in the file. It is safe to run again.

**Upgrading from an earlier embedding model** (Granite or `bge-base-en-v1.5`): its vectors cannot be searched with the new model, so the new one uses new collections. Start Qdrant, stop the other services, then run once from `backend/retriever`:

```powershell
python reembed_collections.py
```

It copies the `_v2` collections (or, if there are none, `chat_messages` and `document_chunks`) into `chat_messages_v3` and `document_chunks_v3` with new vectors. The old collections are only read. Delete them once you are happy with the results, because they still hold the old (encrypted) text. Do not run the script again after using the app, or anything deleted since is copied back. If your `.env` sets `RETRIEVAL_MIN_SIMILARITY`, remove that line so the new default applies.

**Key rules**

- **Back the key up** somewhere safe and separate. If it is lost, the stored chats cannot be recovered.

- **Never commit it.** Keep `.env` out of git. In production, load it from a secrets manager.

- **Rotation:** put the new key first and keep the old one after it, comma separated: `CHAT_ENCRYPTION_KEYS=newkey,oldkey`. New data uses the first key; all keys can read.

- A wrong or missing key stops the service with a clear error instead of returning garbage.

- This protects data **at rest**. Someone who controls the running server and its `.env` can still read the chats.

## Several orchestrators (Redis)

Several copies of the orchestrator can run side by side behind a load balancer such as Nginx, so one can stop without anybody noticing. They need Postgres (`DATABASE_URL`) and the same `REDIS_URL`. The databases stay the truth: Redis holds copies and counts that may be lost at any moment.

| Shared | How | Without Redis |
|---|---|---|
| Logins that were just checked (`login_cache.py`) | Hash of the session id and user id, for `LOGIN_CACHE_SECONDS` (30). A request then asks the database once instead of six times | Every request asks the database |
| Ended logins | A logout, new password, block or deletion marks the login or user, so no copy accepts it and a slow request cannot put it back | The database says so |
| Rate limits (`shared_counts.py`) | Counts under keyed hashes | Each copy counts for itself |
| Live updates (`live.py`) | Pub/Sub: user id and one word, such as `reminders_changed` | Only pages on the same copy hear of it; the others see it when they read next |
| Calls to the records service | Not in Redis: each goes back to the copy that asked (see [the relay](#how-the-retriever-reaches-the-records-service-the-relay)) | Works as before |

Whether someone is an administrator is never kept in Redis. If Redis is down at the moment of a logout, another copy that remembers the login may accept it until its copy ends, 30 seconds at most.

**The Redis user.** Set `REDIS_APP_PASSWORD` in the `.env` of the project root and use `redis://app:<it>@127.0.0.1:6379/0` as `REDIS_URL`: that user may touch only the keys and the channel above.

**Try it** (Docker needed; everything is started apart from your own app and removed again):

```powershell
backend\.venv\Scripts\python.exe deploy\scale\failure_test.py                       # two copies behind Nginx: kill one, stop Redis
backend\.venv\Scripts\python.exe deploy\scale\load_test.py --copies 2 --redis on   # requests per second and database statements
```

Measured on one laptop with 32 requests at once (`GET /api/spaces`, 2026-12-29):

| Orchestrators | Redis | Requests per second | Slowest 5% over | Database statements per request |
|---|---|---|---|---|
| 1 | off | 136 | 447 ms | 6 |
| 1 | on | 198 | 239 ms | 1 |
| 2 | off | 183 | 266 ms | 6 |
| 2 | on | 262 | 198 ms | 1 |

The retriever still runs as one process (see [Known limitations](#known-limitations)). Behind Nginx use the settings of `deploy/scale/nginx.conf`: it passes on the visitor's address, which needs `TRUST_CLOUDFLARE=true` and orchestrators that nobody can reach past Nginx.

## How the retriever reaches the records service (the relay)

Only the **orchestrator** may call the records service. The retriever has no address, token or certificate for it (a test fails if its source names one). Its journal and tracker calls travel like this:

1. For every request a signed-in user makes, the orchestrator sends the retriever a random **ticket** (the `x-relay-ticket` header) that it has issued for that user. It closes the ticket when the request ends.
2. The orchestrator also holds one long stream open to the retriever (`backend/proto/relay.proto`, `RecordsRelay.Serve`, on the retriever's port 50051, with the same `CHAT_SERVICE_TOKEN`). When the retriever needs records, it sends the call down that stream with the ticket.
3. The orchestrator checks the ticket. An unknown, closed or expired one is refused (`PERMISSION_DENIED`) and records is never called. Otherwise the orchestrator **replaces `user_id` in the request with the ticket's user**, so a bug or a compromised retriever cannot read or write another user's records, then calls the records service with `RECORDS_SERVICE_TOKEN` and sends the answer back up the stream.

A ticket works while its request is open (never longer than 10 minutes) and for 120 seconds after, for work that finishes after the answer (indexing a journal entry). If the stream is down, or there is no ticket, the retriever treats records as unavailable: nothing is saved or read, and chat goes on with fixed text for a message about records, as before. The orchestrator reconnects by itself, waiting a random, growing time (up to 8 seconds) between tries. Tickets are random, kept in the orchestrator's memory only and never logged. Several orchestrators may run at once: each has a name of its own at the start of its tickets and on its stream, and the retriever sends a call back to the one that made the ticket.

To lock the records service to the orchestrator, set `RECORDS_TLS_CERT`, `RECORDS_TLS_KEY` and `RECORDS_TLS_CLIENT_CA` in `backend/records/.env`, and `RECORDS_TLS_CA`, `RECORDS_TLS_CLIENT_CERT` and `RECORDS_TLS_CLIENT_KEY` in `backend/orchestrator/.env` (the orchestrator's own certificate). Then a caller with the token but no certificate from that authority is refused. `RECORDS_SERVICE_ADDRESS`, `RECORDS_SERVICE_TOKEN` and `RECORDS_TIMEOUT_SECONDS` go in the orchestrator's `.env` as well. On Render one container shares one environment, so the retriever process can see `RECORDS_SERVICE_TOKEN` there; it has no code that uses it.

## Securing the service links

The retriever and the ingestion service both trust the user id they are given, so they must be sure the caller is the orchestrator.

**Service tokens (required).** Each pair shares one secret:

| Token | Set in | Used for |
|---|---|---|
| `CHAT_SERVICE_TOKEN` | the retriever **and** the orchestrator | gRPC calls to the retriever |
| `INGEST_SERVICE_TOKEN` | the ingestion service **and** the orchestrator | gRPC calls to the ingestion service |
| `RECORDS_SERVICE_TOKEN` | the records service **and** the orchestrator (not the retriever) | gRPC calls to the records service |
| `LLM_SERVICE_TOKEN` | the LLM service **and** the retriever | gRPC calls to the LLM service |

Make each one with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. A service refuses to start without its token, and refuses an example value such as `change_me`. A token shorter than 16 characters only gives a warning. For local development only, `CHAT_ALLOW_NO_AUTH=true` or `INGEST_ALLOW_NO_AUTH=true` lets a service start without a token, and only while it listens on this machine (`CHAT_BIND_HOST` / `INGEST_BIND_HOST` left at `127.0.0.1`). The orchestrator also stops at start-up if `INGEST_SERVICE_TOKEN` is missing.

**TLS between the services (optional locally, on by default on Render).** For a quick local test, run `python make_dev_certs.py` in `backend/orchestrator`. It writes a self-signed certificate valid for one year for `localhost` and `127.0.0.1` into `certs/` (never commit `certs/*.key`). Then set:

| File | Setting |
|---|---|
| `backend/retriever/.env` | `CHAT_TLS_CERT=../orchestrator/certs/server.crt` and `CHAT_TLS_KEY=../orchestrator/certs/server.key` (paths to the files) |
| `backend/ingestion/.env` | `INGEST_TLS_CERT=../orchestrator/certs/server.crt` and `INGEST_TLS_KEY=../orchestrator/certs/server.key` |
| `backend/orchestrator/.env` | `CHAT_TLS_CA=certs/server.crt` and `INGEST_TLS_CA=certs/server.crt` |

On Render, TLS is on by default: `backend/render/start.sh` makes a new self-signed pair at every start (like the service tokens), uses it for both the retriever and the ingestion service, and gives the orchestrator the certificate to check. The pair never leaves the container and is never committed. Setting `CHAT_TLS_CERT` on Render skips this and keeps your own certificate.

For **mutual TLS**, also set `CHAT_TLS_CLIENT_CA` in the retriever, and `CHAT_TLS_CLIENT_CERT` plus `CHAT_TLS_CLIENT_KEY` in the orchestrator. Setting only one of the client certificate and key stops the orchestrator on purpose, because half a pair would silently turn mutual TLS off. In a real deployment use a certificate from your own CA or your hosting provider.

**Ingestion service (TLS optional).** Set `INGEST_TLS_CERT` and `INGEST_TLS_KEY` in the ingestion service and `INGEST_TLS_CA` in the orchestrator (the certificate that signed it). Without them keep port 8100 on an internal network.

**API security headers.** Every API reply carries `nosniff`, a frame ban, a strict content security policy, `no-referrer` and `Cache-Control: no-store`, plus HSTS when `COOKIE_SECURE=true`. The API documentation (`/docs`, `/redoc`, `/openapi.json`) is off unless `API_DOCS=true`.

**Website security headers.** `vercel.json` stops other sites from showing the app in a frame, blocks plugin content and limits what is shared with other sites.

**Qdrant.** `docker-compose.yml` reads `QDRANT_API_KEY` from a `.env` file next to it (not committed). Use the same value as `QDRANT_API_KEY` in the retriever's and the ingestion service's `.env`. The key is sent with every request, so over plain `http` (fine on localhost) it is readable on the network: use `https` for a real deployment. The Qdrant client warns about this ("Api key is used with an insecure connection").

## Deploying (Vercel + Render)

The frontend runs on Vercel. The whole backend runs as **one** Render web service (`backend/render/Dockerfile`): the orchestrator is public, and the retriever, ingestion API and worker listen only inside the container. The search index is Qdrant Cloud.

1. Create a cluster on Qdrant Cloud and note its `https://...` address and API key.
2. Push the code to GitHub. In Render choose **New > Blueprint** and pick the repository and branch (`render.yaml`).
3. Enter `GEMINI_API_KEY`, `GROQ_API_KEY`, `QDRANT_URL` and `QDRANT_API_KEY`. `QDRANT_URL` must be the `https://` address from Qdrant Cloud: with `APP_ENV=production` an `http://` address to another machine stops the backend, because the API key and all data would travel unencrypted. The service tokens and the TLS certificate between the services are made at every start, and `CHAT_ENCRYPTION_KEYS` is made once by Render: copy it somewhere safe.
4. If your Vercel address is not the one in `render.yaml`, change `CORS_ORIGINS`.
5. In Vercel set `VITE_API_BASE_URL=https://<service>.onrender.com` and `VITE_WS_URL=wss://<service>.onrender.com/ws/chat`, put the same address (`https://` and `wss://`) in `connect-src` in both `vercel.json` and `frontend/vercel.json`, then redeploy. The browser refuses any other address.

**Deleting a document** also removes its excerpts and file name from the sources saved with earlier answers (the place stays, shown as "Deleted document"). The text of those answers, chat summaries and facts you approved are not rewritten.

### Keeping original files in a bucket

Optional. With `STORAGE_BUCKET` set, each upload is also stored in an S3-compatible bucket, so a restart in the middle of processing no longer loses the file. The file is encrypted with `CHAT_ENCRYPTION_KEYS` before it leaves the server, the object name holds no file name or user id, the worker fetches it only when the local copy is gone, and deleting the document deletes it (if the bucket cannot be reached, the delete fails and can be retried). The frontend needs no change.

With Neon Object Storage:

1. The Neon project must be in a region that has object storage (see Neon's docs; at the time of writing `us-east-2`, `us-east-1`, `eu-central-1`, `ap-southeast-1`).
2. Create a **private** bucket in the Neon Console, and a credential with the `storage:read` and `storage:write` scopes. The secret is shown once.
3. On Render set `STORAGE_BUCKET`, `AWS_ENDPOINT_URL_S3` (the branch's storage endpoint), `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` and `AWS_REGION`.

Documents uploaded before this was set have no stored original. On Neon's free plan, downloads from the bucket share the project's monthly data transfer allowance with the database, and storage does not expire objects by itself. Losing `CHAT_ENCRYPTION_KEYS` makes the stored files unreadable.

### Keeping data in Postgres

Set `DATABASE_URL` to a Postgres address (for example the pooled address of a Neon project) and all three services use it instead of their SQLite files. Accounts, chats and the document list then survive restarts. Without it nothing changes on your machine.

On Render it is **required**. `render.yaml` sets `APP_ENV=production`, and with that setting the backend refuses to start without `DATABASE_URL` (`DATABASE_URL is required in production; SQLite data would be lost on restart.`) instead of silently using SQLite files that the free plan wipes at every restart. For a throwaway demo where losing data is fine, set `ALLOW_SQLITE_IN_PRODUCTION=true`.

1. Install the requirements again, which adds the Postgres driver.
2. Stop the app, then copy the existing data once, from `backend`: set `$env:DATABASE_URL` and run `.venv\Scripts\python.exe migrate_to_postgres.py`.
3. On Render set `DATABASE_URL`, and set `CHAT_ENCRYPTION_KEYS` to the key the copied data was written with.
4. Search vectors are in Qdrant, not in Postgres. Copy the local collections to Qdrant Cloud, or old data is not found by search.

To run locally against Postgres, put the same `DATABASE_URL` in the `.env` of the orchestrator, retriever and ingestion service. A `DATABASE_URL` in the `.env` of the project root is also picked up by the retriever and ingestion service, so keep it out of there unless you mean that.

Quotes around the address (`"postgresql://..."`) and extra spaces are removed, so a pasted value works. To check an address, run `python -m common.db_check` from a service folder (it reads that folder's `.env`) or in Render's shell: it prints `database ok: host:port/database` or what went wrong, for example `Could not connect to the database at host/db: password authentication failed for user ...`. Errors from a bad address or a failed connection never include the password, at start-up or from this check.

Limits of the free plans:

- Render free has no disk: **accounts, chats and the document list are lost at every restart or sleep**, while their points stay in Qdrant, where nothing can reach them. For lasting data use a paid plan with a disk mounted at `/data` (the disk must be writable by the container's `appuser`).
- Render free has 512 MB of memory. Whether the four processes fit has not been measured. If Render reports out of memory, use a 2 GB plan.
- A free Qdrant cluster is suspended when unused for a week.

## Logging

**Token use.** Every model call logs one line with its step (`answer`, `rewrite`, `care`, `planner`, `facts`, `chat_summary`, `document_summary`, `analysis`, `caption`), model, token counts and the running totals of that process, for example `tokens step=rewrite model=openai/gpt-oss-120b prompt=412 completion=18 calls=3 total_prompt=1204 total_completion=61`. Counts only, never text. Totals start again at every restart. Embedding and rerank calls are not counted, and neither is a stopped answer.

**Staying logged in.** A login ends after `SESSION_MINUTES` (12) without use. Any signed-in request restarts the clock, and the browser reports clicking, typing and scrolling every 2 minutes.

**Source numbers.** Answers show `Source 1`, `Source 2` in the order the sources appear; hovering names the file and page.

**Keeping context apart.** Messages from your other chats reach an answer only when they match closely, at most three, and without the assistant's old answers. With documents selected, other chats are left out. Asking about earlier talk ("what did you suggest last time?") brings both back; this check knows English phrasing only. The prompt tells the model which source wins and which documents are selected.

**When a limit runs out.** With `GROQ_FALLBACK_API_KEY` or `GROQ_FALLBACK_MODELS` in `backend/llm/.env`, a chat call that gets HTTP 429 is tried with the backup key and the same model, then with each backup model. The limited key and model rest for the time Groq asks. A stream never switches once text has appeared. Keys of one Groq organization share its limits, so the second key helps only if it has its own quota. Embeddings, document analysis and picture captions have no backup.


### Watching and protecting the outside calls

**One page for everything:** sign in as an administrator (`python make_admin.py you@example.com` in `backend/orchestrator`, once) and open **Admin**, then **System**, in the side menu (`/system`). It shows what needs a look, which services run, how every outside service is doing, the recent activity and the AI tokens by step, with every kind of call under "All the details". It updates every 5 seconds. Anyone else gets a 404. The orchestrator asks the other services on their usual ports; for a service on another address set `RETRIEVER_METRICS_URL`, `INGESTION_METRICS_URL`, `RECORDS_METRICS_URL` or `LLM_METRICS_URL` in `backend/orchestrator/.env`, and if they have a `METRICS_TOKEN`, the same one. The pages below are the single services' own, for Prometheus and longer trends.

Every call to Groq, Gemini, Cohere and the web search services is counted, timed, limited and cut off while the service keeps failing. The numbers are shown on a dashboard on each service: the retriever at `http://127.0.0.1:9101/`, the ingestion worker at `http://127.0.0.1:9102/`, the records service at `http://127.0.0.1:9103/`, the LLM service at `http://127.0.0.1:9104/` and the orchestrator at `http://127.0.0.1:9105/` (each page links to the others). The retriever's page counts the calls it sends down the relay (`records`) and the orchestrator's page counts the calls it makes to the records service (`records`); the records page counts the calls it receives, by method and outcome (`records (served)`, with no limit or breaker). Both show only method names, outcomes and times. It updates every 2 seconds, has a light and a dark theme, a time window (1, 5 or 15 minutes) and a filter by provider, and a table behind every chart. Prometheus can read the same numbers at `/metrics` (text) and `/metrics.json`. They show, per service and operation, the calls by outcome, how long they took, the calls running now, the limit and whether the breaker is open. The model token totals and the cache hit rates are on the same page. The trend lines start when you open the page, so they fill in while it stays open. Each call also writes one log line with the outcome and the milliseconds. Nothing a user wrote is ever in either.

| Variable | What it does |
|---|---|
| `{NAME}_MAX_CONCURRENT` | Most calls at once to that service (`GROQ`, `GEMINI`, `COHERE`, `TAVILY`, `EXA`, `WIKIPEDIA`, `DUCKDUCKGO`). Defaults: Groq 8, Gemini 8, Cohere 4, others 6. `0` = no limit. |
| `{NAME}_QUEUE_SECONDS` | How long a call waits for a free place before it is refused (default 20). |
| `{NAME}_BREAKER_FAILURES` | Timeouts, connection errors or 5xx replies in a row that open the breaker (default 5; `0` = never). |
| `{NAME}_BREAKER_COOLDOWN_SECONDS` | How long a refused service rests before one test call (default 30). |
| `GROQ_ATTEMPTS`, `GROQ_RETRY_BUDGET_SECONDS` | Groq tries (default 3) and the time all retries may use (default 20 s). A random wait that grows each time separates them. |
| `EMBED_QUERY_CACHE_SIZE`, `EMBED_QUERY_CACHE_SECONDS` | Recent search questions whose vectors are kept (default 512 for an hour; `0` = off). |
| `RESILIENCE_ENABLED` | `false` keeps the counting and turns the limit and the breaker off. |
| `METRICS_PORT`, `METRICS_HOST`, `METRICS_TOKEN` | The metrics page: port (`0` = off), address (default this machine only) and a token that any other address needs (sent as `Authorization: Bearer ...`). |

When Groq is down, a chat message is answered at once with "The language model is not answering right now. Try again in a moment." instead of waiting for a timeout. A person at risk still gets the fixed reply with the helplines.

**Citation check.** A label such as `[C7]` that points at no excerpt is removed from the answer before it is saved. Whether every claim has a citation is not checked.

The orchestrator and the retriever write every line as `time LEVEL [service] [request-id] logger: message`.

- **Request id:** the orchestrator makes one per HTTP request and per WebSocket connection (or takes the incoming `x-request-id` header). It sends it to the retriever as gRPC metadata and to the ingestion service the same way, so one question can be followed across services by searching for its id.

- **Level:** set `LOG_LEVEL` (`DEBUG`, `INFO`, `WARNING`, `ERROR`) in the orchestrator's or the retriever's `.env`. The default is `INFO`.

- **What is logged:** ids, file names, sizes and counts, never message text or file contents. For uploads, refusals (wrong type, empty, too large, a file whose content does not match its type, document limit) are warnings, accepted and duplicate uploads and deletes are `INFO`, and the step-by-step lines (for example "File signature check passed for ...") are `DEBUG`.

- **Ingestion service:** it sets its own level in code (`INFO`) and does not read `LOG_LEVEL` yet, so its `DEBUG` lines only appear if you change that level in `backend/ingestion/main.py` (and `worker.py` for the worker).

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React, TypeScript, Vite |
| API | Python, FastAPI (REST + WebSocket) |
| Login | Server-side sessions with an HttpOnly cookie, password hashing (pwdlib + argon2) |
| Chat history | SQLite, SQLAlchemy, cursor pagination (in the retriever) |
| Encryption | `cryptography` (Fernet), application-level, for messages, titles, document text and Qdrant payload text |
| Service-to-service | gRPC (`grpc.aio`, server streaming for chat), Protocol Buffers; shared service tokens, optional TLS |
| Embeddings | Google Gemini API (dense), FastEmbed (sparse) |
| Vector database | Qdrant |
| AI model | Groq API, `openai/gpt-oss-120b` (streamed) |
| Tests | pytest (backend), Vitest + Testing Library (frontend), ESLint |
| CI | GitHub Actions |
| Containers | Docker (Qdrant locally; `backend/render/Dockerfile` for deployment) |

## Folder structure

```text
day2-bp_app/
├── .github/workflows/ci.yml  # CI: frontend lint, test, build; backend tests
├── .github/dependabot.yml    # weekly pull requests for newer libraries
├── docs/                     # design notes (document ingestion migration plan)
├── frontend/                 # React app
│   ├── vite.config.ts        # Vite + Vitest config
│   └── src/
│       ├── api.ts            # REST calls (+ their tests: api.test.ts)
│       ├── types.ts
│       ├── services/         # chatSocket.ts (WebSocket + heartbeat), storage, identity, documentLimits
│       ├── hooks/            # useChatSocket, useConversations, useChatMessages, useDocuments (upload, list, delete, polling, notices)
│       ├── components/       # Sidebar, MessageList, DocumentPanel, ContextPanel (Sources), toasts (notifications), ...
│       └── pages/            # LoginPage, ChatPage
│                             # *.test.ts files sit next to the code they test
├── backend/
│   ├── orchestrator/         # FastAPI: login, sessions, rate limit, REST + WebSocket relay
│   │   ├── .env              # your settings (not in git)
│   │   ├── .env.example
│   │   ├── main.py           # FastAPI app: CORS, /api routes, /ws/chat
│   │   ├── routes.py         # /api/health, /signup, /login, /logout, /me
│   │   ├── history.py        # /api/conversations and messages (forwards to the retriever)
│   │   ├── documents.py      # /api/documents (checks, upload rate limit, forwards to the ingestion service)
│   │   ├── spaces.py         # /api/spaces, and the check that a space is the user's own
│   │   ├── websocket.py      # /ws/chat (cookie + origin check, heartbeat, rate limit, relay, cancel)
│   │   ├── rate_limit.py     # per-user sliding-window rate limiter
│   │   ├── auth.py           # password hashing, sessions, cookies
│   │   ├── database.py       # SQLite connection
│   │   ├── models.py         # users and sessions
│   │   ├── chat.db           # SQLite database: users and sessions (created automatically)
│   │   ├── chat_client.py    # gRPC client for the retriever (token, optional TLS)
│   │   ├── ingest_client.py  # gRPC client for the ingestion service (token, optional TLS CA)
│   │   ├── make_dev_certs.py # self-signed certificate for local TLS tests
│   │   ├── chat_pb2.py       # generated from chat.proto (not in git)
│   │   ├── chat_pb2_grpc.py  # generated from chat.proto (not in git)
│   │   ├── ingest_pb2*.py    # generated from ingest.proto (not in git)
│   │   ├── pytest.ini
│   │   ├── requirements.txt
│   │   ├── requirements-dev.txt    # adds pytest and httpx
│   │   └── tests/                  # conftest.py, test_rate_limit.py, test_history.py, test_Websocket.py, test_documents.py, test_ingest_client.py, test_chat_client_*.py
│   ├── retriever/            # the retriever (also called the chat service): turns, history, search, LLM, encryption
│   │   ├── .env              # QDRANT_URL, GROQ_*, CHAT_ENCRYPTION_KEYS, CHAT_SERVICE_TOKEN (not in git)
│   │   ├── .env.example
│   │   ├── main.py           # gRPC server: ChatService and HistoryService (token, optional TLS)
│   │   ├── turn/             # one chat turn (LangGraph nodes), one module per part: guard, replay, memory,
│   │   │                     #   rewrite, search, care, answer, approval, run (+ shared, jobs)
│   │   ├── turn_graph.py     # the graph wiring only (which node follows which)
│   │   ├── repository.py     # all SQLite reads and writes, cursor pagination
│   │   ├── database.py       # SQLite connection
│   │   ├── models.py         # conversations and messages (encrypted columns)
│   │   ├── chat.db           # SQLite database: conversations and messages (created automatically)
│   │   ├── crypto.py         # encryption: key loading and the EncryptedText column type
│   │   ├── encrypt_existing.py          # one-off: encrypt data stored as plain text
│   │   ├── migrate_from_orchestrator.py # one-off: copy old chats from the orchestrator's chat.db
│   │   ├── reembed_collections.py       # one-off: move vectors to a new embedding model
│   │   ├── llm.py            # Groq streaming, prompt building
│   │   ├── prompt_budget.py  # keeps the history inside the prompt size limit
│   │   ├── retrieval.py      # hybrid search of chat messages (decrypts the payload text)
│   │   ├── doc_retrieval.py  # read-only hybrid search of document chunks
│   │   ├── embeddings.py     # dense and sparse vectors
│   │   ├── qdrant_store.py   # Qdrant collection and saving (encrypts the payload text)
│   │   ├── chat_pb2.py       # generated from chat.proto (not in git)
│   │   ├── chat_pb2_grpc.py  # generated from chat.proto (not in git)
│   │   ├── test_retrieval.py # tests of the real search code
│   │   ├── pytest.ini
│   │   ├── requirements.txt
│   │   └── tests/            # conftest.py, test_turn.py, test_repository.py, test_grpc.py, test_doc_retrieval.py, ...
│   ├── ingestion/            # the ingestion service: gRPC server (main.py) and worker (worker.py)
│   │   ├── .env.example
│   │   ├── service.py        # gRPC: upload, list, status, delete (ingest_pb2*.py generated, not in git)
│   │   ├── jobs.py           # one document job: parse, analyse, chunk, embed, store
│   │   ├── image_guard.py, image_strip.py, windows_cap.py   # safety checks for pictures and the parser process
│   │   ├── ocr.py, picture_text.py, captions.py             # words in pictures and their descriptions
│   │   ├── worker.py         # background worker (runs at low priority)
│   │   ├── parsers.py, stats.py, analyzer.py, analysis_schema.py, chunking/   # reading and splitting
│   │   ├── qdrant_docs.py    # writes the encrypted chunks to Qdrant
│   │   ├── repository.py, models.py, database.py   # ingest.db: documents and job state
│   │   └── tests/
│   ├── shared_common/        # package `common`: crypto, service_auth, sanitize, embeddings, settings, log
│   ├── proto/
│   │   ├── chat.proto        # orchestrator <-> retriever
│   │   └── ingest.proto      # orchestrator <-> ingestion
│   └── requirements.txt
├── docker-compose.yml        # Qdrant
├── run-all.ps1               # starts everything on Windows
└── README.md
```

There are two `chat.db` files, and each is created automatically the first time its service starts: `backend/orchestrator/chat.db` (users and sessions) and `backend/retriever/chat.db` (conversations and messages, text encrypted). Both hold user data, so keep them out of git (if one is already tracked, run `git rm --cached backend/orchestrator/chat.db` or `git rm --cached backend/retriever/chat.db`).

## Setup

### Requirements

- Python 3.10+ (CI uses 3.12)

- Node.js 18+ (a recent version is recommended: CI uses 22)

- Docker Desktop

- A free [Groq API key](https://console.groq.com/)

### 1. Python environment (one venv for the backend)

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r orchestrator\requirements-dev.txt   # includes requirements.txt + test tools
pip install -r retriever\requirements.txt          # includes groq, SQLAlchemy and cryptography
pip install -e shared_common                       # the shared package `common`
pip install -r ingestion\requirements.txt          # parsers, chunking, Qdrant, Groq
```

### 2. Environment files

Two service tokens are needed before anything starts (see [Securing the service links](#securing-the-service-links)). Make them once:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"   # CHAT_SERVICE_TOKEN
python -c "import secrets; print(secrets.token_urlsafe(32))"   # INGEST_SERVICE_TOKEN
```

`backend/orchestrator/.env`

```env
CHAT_SERVICE_ADDRESS=localhost:50051
CHAT_SERVICE_TOKEN=the_same_token_as_in_the_retriever_env
SESSION_MINUTES=12
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
COOKIE_SECURE=false
COOKIE_SAMESITE=lax
CHAT_RATE_LIMIT_MESSAGES=10
CHAT_RATE_LIMIT_WINDOW_SECONDS=60
```

The settings other than the token have the defaults shown above. The orchestrator no longer needs any `GROQ_*` setting.

| Setting | What it does |
|---|---|
| `CHAT_SERVICE_ADDRESS` | Where the retriever listens. The older name `RETRIEVER_ADDRESS` still works if this one is not set. |
| `CHAT_SERVICE_TOKEN` | Required. The same value as in the retriever's `.env`. Sent with every call. |
| `CHAT_TLS_CA`, `CHAT_TLS_CLIENT_CERT`, `CHAT_TLS_CLIENT_KEY` | Optional TLS to the retriever. Leave empty on one machine. See [Securing the service links](#securing-the-service-links). |
| `SESSION_MINUTES` | How long an idle login lasts. It restarts on signed-in requests and chat messages. |
| `CORS_ORIGINS` | Website addresses allowed to call the API and open the chat WebSocket. Requests that change data from any other address get 403. |
| `COOKIE_SECURE`, `COOKIE_SAMESITE` | Cookie settings. Local (http): `false` and `lax`. Deployed with the frontend and API on different sites: `true` and `none`. `none` requires `true`, or the orchestrator will not start. |
| `APP_ENV` | `production` turns on the production rules: every service refuses to start without `DATABASE_URL`. Leave unset locally. `ALLOW_SQLITE_IN_PRODUCTION=true` lifts that rule for a throwaway demo. |
| `CHAT_RATE_LIMIT_MESSAGES`, `CHAT_RATE_LIMIT_WINDOW_SECONDS` | Each user may send this many messages in any window of this many seconds. |
| `TRUST_CLOUDFLARE` | Optional, default `false`. `true` reads the visitor's IP from Cloudflare's `CF-Connecting-IP` header (only when Cloudflare is in front, as on Render). |
| `LOGIN_IP_LIMIT`, `LOGIN_FAILURE_LIMIT`, `SIGNUP_IP_LIMIT`, `API_IP_LIMIT` (and their `_WINDOW_SECONDS`) | Optional. See [Rate limits](#rate-limits). |
| `LOG_LEVEL` | Optional. `INFO` by default. See [Logging](#logging). |

> `SECRET_KEY` is no longer used. Login used to be a signed JWT, but it is now a server-side session, so you can remove `SECRET_KEY` from your `.env` and `.env.example` (and `PyJWT` from `requirements.txt`).

`backend/llm/.env` (the only place model keys live; copy `backend/llm/.env.example`)

```env
GROQ_API_KEY=your_key_here
LLM_SERVICE_TOKEN=the_token_you_made_for_the_llm_service
```

`GROQ_API_KEY` and `LLM_SERVICE_TOKEN` are required. `GROQ_FALLBACK_API_KEY`, `GROQ_FALLBACK_MODELS` and `CARE_GROQ_API_KEY` moved here from the retriever. `STUDY_GROQ_API_KEY` is an optional key for the Study page alone, so a long study guide does not use up the limits of the chat; without it the main key is used. It has no backup key: when its limit runs out, the page waits. Keys of the same Groq organization share their limits. The service stores nothing, logs no text and knows no user. Port `LLM_SERVICE_PORT` (default 50053) must stay on an internal network, like the others.

`backend/retriever/.env`

```env
QDRANT_URL=http://localhost:6333
QDRANT_API_KEY=
GEMINI_API_KEY=your_key_here
GROQ_MODEL=openai/gpt-oss-120b
LLM_SERVICE_TOKEN=the_token_you_made_for_the_llm_service
CHAT_ENCRYPTION_KEYS=your_generated_key_here
CHAT_SERVICE_TOKEN=the_token_you_made_for_the_chat_service
```

`QDRANT_URL`, `GEMINI_API_KEY`, `LLM_SERVICE_TOKEN`, `CHAT_ENCRYPTION_KEYS` and `CHAT_SERVICE_TOKEN` are required. The service will not start without them.

| Setting | What it does |
|---|---|
| `GEMINI_API_KEY` | Required. Used to make the search vectors. The same key goes in the ingestion service. |
| `GROQ_MODEL`, `LLM_SERVICE_ADDRESS`, `LLM_SERVICE_TOKEN` | The retriever holds no model key. It asks the LLM service (`backend/llm`, port 50053) for every model call, with the same `LLM_SERVICE_TOKEN` as that service. `GROQ_MODEL` only names the model it asks for. |
| `CHAT_ENCRYPTION_KEYS` | The key that encrypts stored messages and titles. Generate it with the command in [Encryption at rest](#encryption-at-rest). Back it up; never commit it. |
| `SEARCH_HASH_KEY` | Optional, same value in the retriever and ingestion. Hashes the keyword search vectors so stored words cannot be looked up with a word list. At least 16 characters. After setting it for existing data, stop the app and run `python rekey_search_index.py` in `backend/retriever` once. It does not change the meaning (dense) vectors, and word frequencies still show. |
| `CHAT_SERVICE_TOKEN` | Required, and the same value in the orchestrator. `CHAT_ALLOW_NO_AUTH=true` skips it for local development only. |
| `QDRANT_API_KEY` | Optional. Must match the key Qdrant was started with (see [Securing the service links](#securing-the-service-links)). |
| `CHAT_BIND_HOST`, `CHAT_SERVICE_PORT` | Where the gRPC server listens. Default `127.0.0.1` and `50051`. Use `0.0.0.0` only in Docker or on a server, and then also set the token and TLS. |
| `CHAT_TLS_CERT`, `CHAT_TLS_KEY`, `CHAT_TLS_CLIENT_CA` | Optional TLS. Set `CHAT_TLS_CERT` and `CHAT_TLS_KEY` together; `CHAT_TLS_CLIENT_CA` turns on mutual TLS. |
| `CHAT_DB_PATH` | Optional. Keeps the retriever's `chat.db` somewhere other than `backend/retriever`. |
| `RETRIEVAL_MIN_SIMILARITY` | Optional. Minimum similarity (0 to 1) for a related message, or a document part when no document is chosen, to be used. Default 0.5, not yet tuned: the scale belongs to the embedding model. |
| `RETRIEVAL_SELECTED_MIN_SIMILARITY` | Optional. The lower floor used when the user ticked documents. Default 0.2. It is never stricter than `RETRIEVAL_MIN_SIMILARITY`. Set it to 0.5 or more to switch the relaxed floor off. |
| `CARE_MODEL`, `CARE_TIMEOUT_SECONDS` | Optional. The model that judges how sensitive a message is (default: `GROQ_MODEL`) and how long to wait for it (default 5 seconds). |
| `CARE_GROQ_API_KEY` | Optional. A separate Groq key used only for that judgement. Without it `GROQ_API_KEY` is used. Groq applies rate limits per organization, so a key from the same organization shares the same limits. |
| `SUMMARY_MODEL`, `SUMMARY_TRIGGER_FRACTION`, `SUMMARY_KEEP_FRACTION`, `SUMMARY_MAX_CHARS`, `SUMMARY_TIMEOUT_SECONDS` | Optional. Chat summaries: the model (default `GROQ_MODEL`; a small one is enough), when to summarize (default when the history passes 0.5 of `PROMPT_BUDGET_CHARS`), how much recent history to keep (0.25), the longest summary (2000 characters) and the timeout (30 s). |
| `FACTS_ENABLED`, `FACTS_MODEL`, `FACTS_LIMIT`, `FACTS_MIN_SIMILARITY`, `FACTS_TIMEOUT_SECONDS` | Optional. Facts about the user: on or off (default `true`), the model that proposes them (default `GROQ_MODEL`), how many related facts go into a prompt (5) and how similar they must be (0.45), and the timeout (20 s). |
| `RERANK_ENABLED`, `RERANK_MODEL`, `RERANK_MAX_CHARS` | Optional. The cross-encoder reranker: on or off (default `true`), the model (default `rerank-v4.0-fast` with Cohere, `Xenova/ms-marco-MiniLM-L-6-v2` locally; try `jinaai/jina-reranker-v2-base-multilingual` locally for other languages) and how much of each text it reads (2000). |
| `COHERE_API_KEY`, `RERANK_PROVIDER`, `RERANK_TIMEOUT_SECONDS` | Optional. With a Cohere key, reranking uses Cohere's API instead of the local model (about 150 MB of memory). `RERANK_PROVIDER` forces `cohere` or `local`; the timeout (default 3 s) keeps a slow API from delaying answers. |
| `RETRY_MIN_SIMILARITY` | Optional. The looser cutoff of the second search of the whole library when the first found nothing. Default 0.35. |
| `CRISIS_HELPLINE_TEXT` | Optional. Text the app adds under every reply to a message classed as a risk to life, for example local emergency and helpline numbers. Write `\n` for a new line. Verify every number yourself. Empty by default. |
| `RETRIEVAL_SMALL_SELECTION_CHUNKS` | Optional. Ticked documents with this many parts or fewer are given to the AI whole. Default 4. |
| `DOC_SUMMARY_MAX_PAGES`, `DOC_SUMMARY_GROUP_CHARS`, `DOC_SUMMARY_CONCURRENCY`, `DOC_SUMMARY_MODEL`, `DOC_SUMMARY_TIMEOUT_SECONDS`, `DOC_SUMMARY_CACHE_SIZE`, `DOC_SUMMARY_MAX_CALLS`, `DOC_SUMMARY_WAIT_SECONDS` | Optional. Whole-document requests: how many pages are read (30), the text per summary call (10000 characters), calls at once (2; Groq's free tier limits tokens per minute), the model (empty = `GROQ_MODEL`; a smaller one such as `openai/gpt-oss-20b` is faster), the time per call (60 s), how many group summaries are kept in memory (400), the most calls one question starts (12) and how long it waits for them (45 s; keep it well under the browser's 70 s). |
| `PROMPT_BUDGET_CHARS` | Optional. Size limit of the whole prompt. Default 24000. |
| `DOC_BUDGET_CHARS` | Optional. How much document text goes into one prompt. Default 12000. |
| `PAST_BUDGET_CHARS`, `MAX_PAST_MESSAGE_CHARS`, `MAX_HISTORY_MESSAGE_CHARS` | Optional. Size limits for the related past messages (all of them, default 3000; each one, default 600) and for each message of the chat history (default 3000). If Groq still says a request is too large, it is sent again with less history, document text and past messages. |
| `MAX_AVAILABLE_DOCUMENTS` | Optional. Most document names told to the AI when no document is ticked. Default 50. |
| `MAX_QUERY_CHARS` | Optional. Longest question accepted. Default 4000. |
| `LOG_LEVEL` | Optional. `INFO` by default. |

Add these to `backend/orchestrator/.env` (the defaults are shown; the token is required, and the orchestrator will not start without it):

```env
INGEST_SERVICE_ADDRESS=localhost:8100
INGEST_SERVICE_TOKEN=the_same_token_as_in_the_ingestion_env
INGEST_TLS_CA=
MAX_UPLOAD_MB=10
DOC_UPLOAD_RATE_LIMIT=5
```

`backend/ingestion/.env` (copy `.env.example`)

```env
QDRANT_URL=http://localhost:6333
QDRANT_API_KEY=
CHAT_ENCRYPTION_KEYS=exactly_the_same_keys_as_the_retriever
INGEST_SERVICE_TOKEN=a_long_random_token
GEMINI_API_KEY=your_key_here
GROQ_API_KEY=your_key_here
# optional: a separate Groq key used only for describing pictures
CAPTION_GROQ_API_KEY=
```

The ingestion worker will not start without `GEMINI_API_KEY`, the ingestion service will not start without `INGEST_SERVICE_TOKEN`, and a different `CHAT_ENCRYPTION_KEYS` than the retriever's means document text cannot be read back.

| Setting | What it does |
|---|---|
| `INGEST_SERVICE_TOKEN` | Required, and the same value in the ingestion service and the orchestrator. |
| `CHAT_ENCRYPTION_KEYS` (ingestion) | The same keys as the retriever. Document text and file names are encrypted with them. |
| `QDRANT_URL`, `QDRANT_API_KEY` | The same Qdrant as the retriever. `http://` is fine to this machine (`localhost`) or a Docker service name (`qdrant`); anywhere else use `https://`, which `APP_ENV=production` requires. The client is built in one place, `common/qdrant.py`. |
| `INGEST_BIND_HOST`, `INGEST_PORT` | Where the ingestion service listens (gRPC). Default `127.0.0.1` and `8100`. |
| `GROQ_API_KEY`, `INGEST_ANALYSIS_MODEL`, `INGEST_ANALYSIS_ENABLED` | Stage 1 of chunking: an AI model picks how a document is split. Without a key, or with `INGEST_ANALYSIS_ENABLED=false`, fixed rules choose and the upload still works. |
| `CAPTION_GROQ_API_KEY`, `CAPTION_MODEL` | Picture descriptions. Without a separate key, `GROQ_API_KEY` is used. `CAPTION_MODEL=off` sends no pictures to Groq. |
| `OCR_ENABLED` | `false` stops reading words from pictures and scans. Default `true`. |
| `MAX_UPLOAD_MB`, `MAX_DOCS_PER_USER` | 10 MB and 20 documents. Keep `MAX_UPLOAD_MB` equal in the orchestrator, the ingestion service and (as `VITE_MAX_UPLOAD_MB`) the frontend. |
| `INGEST_SEMANTIC_MAX_CHARS`, `INGEST_SEMANTIC_PERCENTILE`, `INGEST_JOB_TIMEOUT_SECONDS` | Tuning. Defaults 80000, 90 and 300. |
| `INGEST_DB_PATH`, `INGEST_UPLOAD_DIR` | Defaults `./ingest.db` and `./data/uploads`. |
| `INGEST_ALLOW_NO_AUTH` | Development only, localhost only: start without a token. |
| `INGEST_SERVICE_ADDRESS`, `INGEST_TLS_CA` (orchestrator) | Where and how the orchestrator reaches the ingestion API. |
| `HISTORY_TIMEOUT_SECONDS` (orchestrator) | How long loading a chat may take. Default 25. |
| `JOURNAL_SUMMARY_RATE_LIMIT`, `JOURNAL_SUMMARY_TIMEOUT_SECONDS` (orchestrator) | Journal summaries ask the model: per user per minute (default 6), and how long one may take (default 60 s). |
| `RECORDS_RATE_LIMIT` (orchestrator) | Tracker requests per user per 60 seconds. Default 120. |
| `RECURRING_RATE_LIMIT` (orchestrator) | Requests to list, save and delete recurring expenses, per user per 60 seconds. Default 60. |
| `REMINDERS_RATE_LIMIT` (orchestrator) | Requests to list, save, delete and tick off reminders, per user per 60 seconds. Default 120. |
| `SPACES_RATE_LIMIT` (orchestrator) | Requests to list, create, rename and delete spaces, per user per 60 seconds. Default 60. |
| `STUDY_RATE_LIMIT`, `STUDY_ASK_RATE_LIMIT`, `STUDY_GENERATE_RATE_LIMIT`, `STUDY_REQUEST_TIMEOUT_SECONDS` (orchestrator) | Study page requests per user per 60 seconds (default 120), questions asked there per user per 60 seconds (default 20), flashcard sets per user per hour (default 10), and how long making one may take (default 150 seconds). |
| `STUDY_NOTES_CHARS` (retriever) | How many characters of notes one answer on the Study page may read (default 16000). It replaces `DOC_BUDGET_CHARS` there. |
| `STUDY_MODEL`, `STUDY_TIMEOUT_SECONDS` (retriever) | The model that writes study questions (default `GROQ_MODEL`) and how long one call may take (default 60 seconds). |
| `UNDERSTAND_ENABLED` (retriever) | The model reads each chat message first and decides whether it is for the Tracker, the Journal or ordinary chat (default `true`; `false` = rules only). It adds one model call per message, made with `GROQ_FALLBACK_API_KEY` first when that is set (the main key is then its backup). |
| `TRACKER_MODEL`, `TRACKER_TIMEOUT_SECONDS` (retriever) | The model that reads what a message is for and copies records out of it (empty = the chat model) and how long to wait for it (default 5 s). If it fails, the built-in rules read the message. |
| `DOC_UPLOAD_RATE_LIMIT` (orchestrator) | Uploads per user per 60 seconds. Default 5. |

Ports: Qdrant 6333, LLM service 50053, retriever 50051, orchestrator 8000, frontend 5173, **ingestion 8100**.

`.env` in the project root (next to `docker-compose.yml`, only needed if Qdrant should require an API key)

```env
QDRANT_API_KEY=the_same_key_as_in_the_retriever_and_ingestion_env
```

`frontend/.env`

```env
VITE_API_BASE_URL=http://localhost:8000
VITE_WS_URL=ws://localhost:8000/ws/chat
# VITE_MAX_UPLOAD_MB=10   (optional; keep equal to MAX_UPLOAD_MB in the orchestrator)
```

**Never commit `.env` files, either `chat.db`, the encryption key, the service tokens or TLS private keys.** The `.env` files and databases are listed in `.gitignore`. Only `.env.example` files belong in git.

### 3. Frontend packages

```powershell
cd frontend
npm install
```

If you add the tests to an existing checkout, also run `npm i -D vitest jsdom @testing-library/react` and add `"test": "vitest run"` to the `scripts` in `package.json`.

## Running the app

### Option A: one command (Windows)

From the project root:

```powershell
.\run-all.ps1
```

This starts Qdrant (Docker) and opens separate windows for the LLM service, the retriever, the ingestion API, the ingestion worker (at low priority), the orchestrator and the frontend. The first retriever start downloads the small keyword (BM25) model. Wait for `Chat service running on port 50051` before chatting.

### Option B: manually

```powershell
# 1. Qdrant
docker compose up -d

# 2a. LLM service (in backend\llm, venv active)
python main.py

# 2. Retriever (in backend\retriever, venv active)
python main.py

# 3. Ingestion service (in backend\ingestion, venv active)
python main.py

# 4. Ingestion worker (in backend\ingestion, venv active, its own window)
python worker.py

# 5. Orchestrator (in backend\orchestrator, venv active)
uvicorn main:app --reload --port 8000 --ws-max-size 65536

# 6. Frontend (in frontend)
npm run dev
```

Start the retriever, the ingestion API and the ingestion worker before the orchestrator. The worker is what turns an uploaded document from `pending` into `ready`. Then open **http://localhost:5173** and create an account. The frontend must run on an address listed in `CORS_ORIGINS` (by default port 5173) because the backend only allows those addresses.

### Quick checks

- API health: http://localhost:8000/api/health should return `{"status": "healthy"}`.

- Qdrant dashboard: http://localhost:6333/dashboard.

- Ingestion: its window should say `Ingestion service running on 127.0.0.1:8100 (gRPC)`.

## Tests

The tests need no Qdrant, Groq key or Docker. The backend tests replace the retriever, Qdrant and the AI with fakes and use a temporary SQLite file per test, so the real `chat.db` files are never touched. The retriever tests use a throw-away encryption key.

```powershell
# Orchestrator: rate limiter, pagination, WebSocket relay, heartbeat, auth checks, documents (the runner prints the count)
cd backend\orchestrator
pytest

# Retriever: turns, repository, gRPC, encrypted columns, document search (the runner prints the count)
cd backend\retriever
pytest

# Real search code: run on its own, because the tests above replace this module with a fake
pytest test_retrieval.py

# Ingestion: parsers, chunking, Qdrant storage, jobs, worker, routes (fake embeddings and a fake Qdrant)
cd backend\ingestion
pytest

# Shared package (crypto, service token, sanitizer)
cd backend\shared_common
pytest

# Frontend: API calls, heartbeat, rate-limit handling, history hooks, documents (upload, polling, selecting, notices) and Sources (the runner prints the count)
cd frontend
npm test
npm run lint      # ESLint
npm run build     # type-checks with tsc, then builds
```

Useful variations:

```powershell
pytest tests/test_history.py          # one backend file
pytest -k rate                        # tests whose name contains "rate"
npx vitest                            # frontend watch mode (re-runs on save)
npx vitest run src/api.test.ts        # one frontend file
```

### Checking reply quality and search tuning

Two scripts in `backend/retriever` use the real AI services (your keys and quota) with invented messages only. They are not part of the tests.

```powershell
python evaluate_replies.py --care-only   # does each sample get the right care level?
python evaluate_replies.py --show        # also write and check the replies (waits between samples)
python tune_similarity.py                # which RETRIEVAL_MIN_SIMILARITY fits the embedding model
```

The reply checks are simple text rules, so read the replies too. A missed risk message makes `evaluate_replies.py` exit with an error. `tune_similarity.py` only prints a suggestion; the same setting also affects document search when no document is ticked.

### Checking answer quality (Ragas)

`backend/evals` scores the answers about documents, and the administrator's **Quality** page (`/quality`) shows the result. It logs in to the running app as an ordinary test account, uploads seven invented documents, asks the 24 questions of `questions.json` (each about five of the documents) in new chats (deleted afterwards) and lets another AI model judge the answers with [Ragas](https://docs.ragas.io). No user's chat is ever read.

Once: sign up an account only for this, then

```powershell
cd backend/evals
py -m venv .venv
.venv\Scripts\python -m pip install --only-binary=:all: -r requirements.txt   # its own environment, never the app's
copy .env.example .env                       # fill in the account, the judge's key and model
.venv\Scripts\python judge.py --check        # can this judge tell a right answer from a wrong one?
```

Then, with the app running (`--resume` and `--again` do not need it once every answer is saved):

```powershell
.venv\Scripts\python evaluate_rag.py --note "new reranking"
.venv\Scripts\python evaluate_rag.py --no-judge   # only collect the answers: needs no judge key
.venv\Scripts\python evaluate_rag.py --resume     # go on after a stop, or score a --no-judge run
.venv\Scripts\python evaluate_rag.py --again      # score the newest run's answers in a new run, with another judge
```

- **Scores of the AI judge** (0 to 1): faithfulness, answer relevancy, answer accuracy (does it agree with the right answer), context precision and context recall (higher is better), and noise sensitivity for useful and for unrelated passages (**lower** is better). About 10 calls for each question and 1 more for each passage found, or 3 more when the answer holds a statement the right answer does not; 1 call for a question without an answer: roughly 400 to 460 calls for all 24, more if many answers are wrong. A free daily limit may not be enough for one go. Noise sensitivity uses Ragas' formula but leaves out the calls that cannot change it. A judge whose name starts with `gemini` is asked at Google (`EVAL_GEMINI_API_KEY`), any other at Groq (`EVAL_GROQ_API_KEY`). The free limits differ by model and change, so look them up in the provider's console; after a daily limit, go on with `--resume`. The judge's replies are kept in `backend/evals/cache` (not in git), so nothing is asked twice.
- **Kinds of questions**: simple, reworded, table, two documents, conflicting documents, rules and sums, wrong assumption, and no answer in the documents. The report averages each kind on its own. A question without an answer is only checked for saying so (**Says there is no answer**) and counts in no other score.
- **Counted without AI**: every question names the passages its right answer stands on. **Found** is the part of them the search brought, **Cited** the part the answer names with its `[C1]` labels.
- **Judging by hand**: on the page, an administrator answers four questions about each answer with yes, partly or no. The AI's scores of that answer are sent only afterwards. The page then shows how often you and the AI agree; the two are never averaged. A run with only one or two answers shows its averages after you have judged them, since they would give the scores away.
- **Report**: **Open the report** shows the whole run for someone who did not run it: summary, average scores, the scores of each question, every question with the right answer, InfoMate's answer and the passages, your judgements, how it was tested and what to keep in mind. **Download PDF** gives the same as a file. Both show the AI's scores of every answer, so the page asks first while some are not judged. The PDF is made on the server with ReportLab and has Western characters only.
- **Discord:** when GitHub evaluates a pull request into `main`, the finished run is reported to the channel whose webhook is in `EVAL_DISCORD_WEBHOOK`: a short message with the result, the key scores, how they moved since the last comparable run and the weakest answers, then the whole report as a PDF (`report_pdf.py`): all scores, every answer and the corpus. No other run is sent by itself. By hand, `python discord_report.py` sends the newest run (address in `backend/evals/.env`) and `--show` only prints it. Treat the address like a password.
- Runs are files in `backend/evals/runs` (not in git), so the page works where the backend and the files are on one machine (`QUALITY_RUNS_DIR` for another folder). Runs are compared only with the same judge and the same questions and documents.
- The passages are what the search found. The prompt may leave out the weakest when `DOC_BUDGET_CHARS` is full: a high context recall with an incomplete answer points there.

### Continuous integration

`.github/workflows/ci.yml` runs on every pull request and on every push to any branch (a Dependabot branch only through its pull request):

- **Frontend:** `npm ci`, `npm run lint`, `npm test`, `npm run build` (Node 22).

- **Answer quality:** the plain tests of `backend/evals` (no Ragas, no key, no scoring).

- **Answer quality (Ragas), only for a pull request into `main`:** after all other checks, `backend/evals/ci_app.sh` starts the whole app empty in Docker with made-up secrets, and `ci_run.py` asks the 24 questions, scores them and compares them with the scores of `main` (`gate.py`). It is red when a score is **more than 20% worse** (measured a second time first, and judged on the mean of both), when at least 2 more questions without an answer get an invented one, or when it **could not be measured**, which the summary says. After a used-up limit choose **Re-run failed jobs**: it goes on where it stopped. After the merge the job **Scores of main** puts the scores on the branch `quality-baseline`. With other questions, documents or another judge there is nothing to compare with, so that pull request passes and sets the new scores. It needs the environment `ragas` with the secrets `GROQ_API_KEY`, `GEMINI_API_KEY` and `EVAL_DISCORD_WEBHOOK`. A red check only stops a merge once `main` has a ruleset that requires it.

- **Shared package:** runs the `shared_common` tests.

- **Backend (orchestrator, retriever, ingestion):** installs `requirements-dev.txt`, generates the gRPC Python files from `backend/proto` (they are not stored in git), then runs `python -m pytest` (Python 3.12).

Some modules read a secret when they are imported (for example the Groq key, or `INGEST_SERVICE_TOKEN` in the orchestrator), and a real `.env` is never in git. The workflow's `Test` step therefore gives the tests dummy values. If CI fails at collection with a "... is missing" error, add the missing variable there.

## Pictures

You can upload a picture on its own, or a PDF or Word file with pictures in it.

| What | How it is understood |
|---|---|
| Words in a picture | Read on your own computer with OCR ([RapidOCR](https://github.com/RapidAI/RapidOCR)). |
| What a picture shows | Described by a Groq [vision model](https://console.groq.com/docs/vision). |
| A scanned page full of text | Read on your own computer only. |

**Privacy.** Up to 20 pictures per document are **sent to Groq** to be described. The default model is `qwen/qwen3.8-27b`, which Groq lists as a preview model. Set `CAPTION_MODEL` to use another one, or to `off` to send nothing. With it off, words are still read, but a picture without words stays unknown. A file where nothing can be read is still kept, and the app says it does not know what it shows.

**Accepted picture files.** PNG, JPG and WebP, up to 5 MB (`MAX_IMAGE_MB`), 25 million pixels and 10,000 pixels per side. SVG, GIF, HEIC and animations are not accepted.

**Safety.**

- The file's content is checked, not only its name, and huge pictures are refused before they are opened.
- Pictures are opened in a separate process with a memory limit. On Windows it also cannot start other programs. It is not a full sandbox.
- Place and camera data, hidden notes and anything added to the end of the file are removed before the picture is stored. Photos inside PDF or Word files keep their data in the original file.
- Lines in a picture that look like orders to the AI are removed. This cannot catch every wording.

**Limits.** OCR reads English and Chinese, not Devanagari, and not handwriting reliably. It reads at most 30 scanned pages (`MAX_OCR_PAGES`) in 180 seconds (`OCR_TIME_BUDGET_SECONDS`) and 10 other pictures (`MAX_PICTURE_OCR`) per document. It needs about 700 MB of memory, so `render.yaml` turns it off.

## Web search

Off by default. The **Web** switch next to **Documents** has three settings:

| Setting | What happens |
|---|---|
| **Off** | Nothing is searched online, also when you retry or regenerate. |
| **Auto** | The app searches only when a question needs it. |
| **Once** | Searches for the next question, then goes back to Off. |

When the switch is on, **Search the web** under the newest answer asks again with a search.

**What you see.** Small numbers in the answer point to the pages used. Under the answer, **From the web** shows the search words and the number of results. The first two used pages are listed; **+ more sources** shows the rest.

| Service | Key (retriever environment) |
|---|---|
| Tavily | `TAVILY_API_KEY` |
| Exa | `EXA_API_KEY` |
| Wikipedia | none, but set `WEB_CONTACT` (see below) |
| DuckDuckGo Instant Answer | none |

Wikipedia refuses requests that give no contact: set `WEB_CONTACT` to a web address or email you are happy to send to Wikimedia with each search. A service without its key is skipped. Check each provider's current free limits when you sign up.

**When it searches.** Never when the switch is off, for a message judged sensitive, grief or risk, or one that looks like it holds an email address, a long number, a password or a key. In *auto*, code settles clear cases and a small model call decides the rest; if that call fails or is unsure, nothing is searched.

**Privacy.** Only a short query is sent, shown under the answer. The model that writes it sees your questions only, never answers, documents or saved facts. Pattern matching cannot catch every private detail (a name, a health problem said casually), so leave the switch off for private matters.

**Safety.** The app contacts only those four fixed addresses and never opens a page link itself. Page text is cleaned, pages that try to give instructions are dropped, the answer model has no tools, and links are shown only for plain web addresses. A page can still be wrong or slant an answer: check the source.

Optional settings: `WEB_SEARCH_ENABLED` (`false` turns it off), `WEB_SEARCHES_PER_HOUR` (30 per user), `WEB_SEARCHES_PER_DAY` (200 for everyone), `WEB_MAX_RESULTS` (5), `WEB_BUDGET_CHARS` (5000), `WEB_DECIDE_MODEL`, `WEB_DECIDE_TIMEOUT_SECONDS` (5), `WEB_TIMEOUT_SECONDS` (8), `WEB_SEARCH_TIMEOUT_SECONDS` (12).

## Troubleshooting

**Chat sends me back to the login page**

- Your session is missing, wrong or expired (it ends after `SESSION_MINUTES` without a message, or when you log out). Log in again.

- Open the app and the API on the same host name: `localhost` and `127.0.0.1` count as different sites, so the cookie will not be sent if you mix them.

**Chat shows "offline" and never connects (close code 4403)**

- The website you opened is not in `CORS_ORIGINS`. Add its address (for example `http://localhost:5173`) to `backend/orchestrator/.env` and restart the orchestrator.

**"You are sending messages too quickly"**

- You hit the rate limit. Wait for the countdown, or raise `CHAT_RATE_LIMIT_MESSAGES` in `.env` for local testing and restart the orchestrator.

**"Something went wrong" on every message, or the chat list says the service is unavailable**

- The retriever is probably not running or not reachable at `CHAT_SERVICE_ADDRESS`. Start it and try again. The orchestrator reconnects by itself on the next message.

- If the retriever is running but the answer fails, check its window for the error. A missing `GROQ_API_KEY` in `backend/llm/.env`, or an `LLM_SERVICE_TOKEN` that differs between `backend/llm/.env` and `backend/retriever/.env`, is a common cause: the model key lives only in the LLM service.

- If you just turned on the token or TLS, check that `CHAT_SERVICE_TOKEN` is identical in both `.env` files and that `CHAT_TLS_CA` points to the certificate that signed the retriever's one. A mismatch looks the same as "service unavailable" or "unauthenticated" in the logs.

**The retriever or the ingestion service refuses to start and talks about a service token**

- `CHAT_SERVICE_TOKEN` (retriever) and `INGEST_SERVICE_TOKEN` (ingestion) are required, and an example value like `change_me` is refused. Make one (see [Setup](#2-environment-files)) and put the same value in the orchestrator's `.env`.

**Orchestrator fails with "INGEST_SERVICE_TOKEN is missing from orchestrator environment"**

- Add `INGEST_SERVICE_TOKEN` to `backend/orchestrator/.env` (the same value as in `backend/ingestion/.env`). The check runs when the module is imported, so it also stops the tests and CI if the variable is not set.

**Orchestrator fails with "Set both CHAT_TLS_CLIENT_CERT and CHAT_TLS_CLIENT_KEY, or neither."**

- Mutual TLS needs both files. Set both, or clear both.

**Answers work but never use older messages**

- Qdrant may be down. The chat still answers from the recent history, and the error is logged in the retriever window. Start Qdrant (`docker compose up -d`).

**Retriever fails to start with "CHAT_ENCRYPTION_KEYS is not set"**

- Generate a key (see [Encryption at rest](#encryption-at-rest)) and add it to `backend/retriever/.env`.

**"Could not decrypt a stored value: wrong key, or the data was changed"**

- The key in `CHAT_ENCRYPTION_KEYS` is not the one that encrypted the data. Put the original key back. If you rotated keys, keep the old one after the new one, separated by a comma.

**My old chats are missing after the upgrade**

- Chats used to be stored by the orchestrator. Stop both services, then from `backend/retriever` run `python migrate_from_orchestrator.py ..\orchestrator\chat.db`, followed by `python encrypt_existing.py --qdrant`. Run them in this order, because the copy step writes plain text.

**Orchestrator fails with "COOKIE_SAMESITE=none requires COOKIE_SECURE=true"**

- Set `COOKIE_SECURE=true` (needs https), or use `COOKIE_SAMESITE=lax` for local development.

**Chat list or messages do not load**

- Check that the orchestrator and the retriever are running and the browser is not showing "API unreachable". The chat list and messages come from the server, so they need both (a failed load shows a Retry button).

**A document is stuck on "Queued" or "Processing"**

- The ingestion **worker** is probably not running. The API only accepts the file; the worker reads and stores it. Start it with `python worker.py` in `backend\ingestion` (or use `run-all.ps1`). A job that was cut off in the middle starts again by itself.

**Uploading says "The document service is unavailable" (or "could not handle the request")**

- The ingestion service is not running at `INGEST_SERVICE_ADDRESS` (start it and look at its window), or `INGEST_SERVICE_TOKEN` is not the same in `backend/orchestrator/.env` and `backend/ingestion/.env`.

**A document ends as "Failed"**

- The message under it says why: the file is damaged or not the type its name says, it has no readable text (a scan that OCR could not read, for example one in Nepali), it is too large or too long, or reading it took too long. Fix or replace the file and upload it again.

**Uploading a picture says only .pdf, .docx, .txt and .md are accepted**

- A service or the page is still running old code. Close the service windows, run `.\run-all.ps1` again and reload the page with Ctrl + Shift + R.

**A picture gets no description**

- Check that `CAPTION_GROQ_API_KEY` or `GROQ_API_KEY` is set in `backend/ingestion/.env` and that `CAPTION_MODEL` is not `off`. Look for `Could not caption a picture` in the ingestion worker window. Then delete the document and upload it again.

**A document keeps showing "Deleting"**

- The search index (Qdrant) could not be reached when you deleted it. Start Qdrant and click the × again.

**I asked about a document and the answer says it is not there**

- If you ticked the document, the AI gets its best parts (or all of it, when it is short), so check that the file really contains the answer and has text (OCR of scans reads English and Chinese only). If you ticked **nothing**, only parts that clearly match the question are used, so a vaguely worded question can find nothing. Tick the document, or name it in your question.

**The ingestion service fails to start**

- `INGEST_SERVICE_TOKEN` and `CHAT_ENCRYPTION_KEYS` are both required. Use the same `CHAT_ENCRYPTION_KEYS` as the retriever, or document text cannot be read when you ask about it.

## Known limitations

- **Whole documents are read only on request.** An ordinary question about a document with more than 4 parts gives the AI only its best matching parts. A request such as "summarize this document" (with the document ticked) reads about the first 30 pages of it.

- **The job queue is a database table** and the worker is a single process. For several workers, move claiming to Redis or a proper queue.

- **Uploaded files sit on disk unencrypted** for the seconds a job runs, then they are deleted. Without a storage bucket the original files are not kept (see [Keeping original files](#keeping-original-files-in-a-bucket)).

- **Ingestion shares the encryption key with the retriever on purpose** (one trust zone). Keep both in the same secrets manager.

- **The ingestion port must stay on an internal network** (or use TLS), because the ingestion service trusts the user id it receives, like the retriever.

- **Backup:** `.\backup.ps1` copies the three SQLite databases and the originals folder into `backups/<date_time>`, safely while the app runs. It does not copy `.env` files: keep `CHAT_ENCRYPTION_KEYS` somewhere else too, or a backup cannot be read. To restore, stop the app and copy the files back.
- **Library:** the sidebar's **Library** link opens a page with your own uploads: search by file name; tabs Recent (10 newest), PDF, DOC (`.docx`), TXT, MD, Image and Scanned; open a PDF or download other files; upload and delete. Files uploaded before originals were kept cannot be opened: delete and upload them again.
- **Upload limits:** PDF 10 MB, DOCX and pictures 5 MB, TXT and MD 2 MB per file, 100 MB and 20 documents per user (`MAX_PDF_MB`, `MAX_DOCX_MB`, `MAX_TXT_MB`, `MAX_MD_MB`, `MAX_IMAGE_MB`, `MAX_TOTAL_MB`, `MAX_DOCS_PER_USER` for ingestion). Originals are kept encrypted in `backend/ingestion/data/originals` (`ORIGINALS_DIR`), or in the bucket when `STORAGE_BUCKET` is set; `KEEP_ORIGINALS=false` keeps none.
- **Tables:** Word and Markdown tables are read as marked. In PDFs they come from drawn lines or, without lines, from aligned columns (empty cells allowed; long text beside short labels counts). Scanned pages and larger pictures on text pages (`MAX_PICTURE_OCR`, 10 per file) use the positions of the recognised words; tilted pages are levelled and unclear ones read twice. Badly aligned or mostly empty tables can still be missed, two columns of short phrases can still be taken for a table, and handwriting is not read reliably. A `|` inside a cell is stored as `¦`.
- **Word file size:** the XML elements of every part count towards `MAX_DOCX_ELEMENTS`. Long file names are shortened before the extension.
- **No web pages, no sharing:** URLs cannot be ingested, and documents cannot be shared between users.

- **The limits that only stop floods are in memory.** Each orchestrator counts them for itself, like the number of open chat connections; the others are shared when `REDIS_URL` is set (see [Rate limits](#rate-limits)). The "question in progress" locks are always in memory.

- **Paused fact approvals need one process.** A run paused for approval is saved in the database, but the live part of a run is in memory, so the retriever must run as a single process (as it does today).

- **A proposal can be lost.** Facts are proposed a few seconds after the answer. If the tab is closed (or the connection drops) before that, the turn is stopped and nothing is proposed for that question. Once a proposal has arrived it is kept until you decide, also after a reload.

- **Search quality is measured on invented documents only** (`backend/evals`). The similarity cutoffs are not tuned for the current embedding model, and the keyword search (BM25) and the default reranker are English models, so Nepali or mixed-language questions find less. A set of real questions is the next step.

- **No email verification or account deletion yet.** For the same reason sign-up still says when an email is already registered, unless an invite code (`SIGNUP_CODE`) is set.

- **Encryption covers text at rest only.** Ids, roles, timestamps and the search vectors are not encrypted, and neither are user names and emails in the orchestrator's database. Use a locked-down Qdrant (API key, internal network) and disk encryption for the rest. The encryption key sits in a `.env` file; in production use a secrets manager.

- **TLS between the services is optional and off by default.** Without it the orchestrator and the retriever talk over plain gRPC (still with the service token) and the retriever trusts the user id it receives, so keep that port on an internal network or turn TLS on before deploying. The Qdrant API key is only encrypted in transit if Qdrant is reached over `https`.

- **The ingestion service logs at `INFO` only** and does not carry the request id yet (see [Logging](#logging)).


## Changing the gRPC contract

`backend/proto` holds the only copy of each contract. If you edit one, regenerate the Python files into **both** services that use it, from the project root:

```powershell
python -m grpc_tools.protoc -I backend/proto --python_out=backend/retriever --grpc_python_out=backend/retriever backend/proto/chat.proto
python -m grpc_tools.protoc -I backend/proto --python_out=backend/orchestrator --grpc_python_out=backend/orchestrator backend/proto/chat.proto
python -m grpc_tools.protoc -I backend/proto --python_out=backend/orchestrator --grpc_python_out=backend/orchestrator backend/proto/ingest.proto
python -m grpc_tools.protoc -I backend/proto --python_out=backend/ingestion --grpc_python_out=backend/ingestion backend/proto/ingest.proto
# the records relay: retriever and orchestrator; records.proto: records, retriever and orchestrator
python -m grpc_tools.protoc -I backend/proto --python_out=backend/retriever --grpc_python_out=backend/retriever backend/proto/relay.proto
python -m grpc_tools.protoc -I backend/proto --python_out=backend/orchestrator --grpc_python_out=backend/orchestrator backend/proto/relay.proto
python -m grpc_tools.protoc -I backend/proto --python_out=backend/orchestrator --grpc_python_out=backend/orchestrator backend/proto/records.proto
```

Then restart both services. The generated `*_pb2.py` and `*_pb2_grpc.py` files are not stored in git (`.gitignore` skips them), so a fresh checkout has to generate them with these commands, and CI does the same. A question is one server-streaming `Chat` call (events: `Context`, `Token`, `Done`); history is two simple calls, `ListConversations` and `ListMessages`.

## Screenshots

login:

<img width="1887" height="849" alt="image" src="https://github.com/user-attachments/assets/3a99f6b9-1f43-4c17-bbba-9f83c70f758b" />

signup:

<img width="1899" height="868" alt="image" src="https://github.com/user-attachments/assets/aa3ac9f6-71c8-4079-a1a9-141447f15f8d" />

chat app:

<img width="1916" height="859" alt="image" src="https://github.com/user-attachments/assets/aa200b92-79e2-4b74-b3af-6a64f5daa3af" />


doc ingestion feature:

<img width="1516" height="854" alt="image" src="https://github.com/user-attachments/assets/5260e289-3816-4ac3-b266-151b88a0b583" />


doc attachment:

<img width="836" height="216" alt="image" src="https://github.com/user-attachments/assets/e4e1f786-342e-419d-b21b-727d39235dda" />


library page:


<img width="1906" height="917" alt="image" src="https://github.com/user-attachments/assets/4fe478ac-e363-4d9b-abd4-97e6fbb41e0d" />

picture upload:

<img width="750" height="113" alt="image" src="https://github.com/user-attachments/assets/8cdc6203-d5dd-4bad-998a-8bfbf5f432c9" />


question about a picture:
<img width="1568" height="901" alt="image" src="https://github.com/user-attachments/assets/1f8a6acb-e760-48c4-bd79-751e8af20a44" />


web search switch:

<img width="883" height="229" alt="image" src="https://github.com/user-attachments/assets/1f668330-2228-44de-901a-29215aee6353" />


web search answer with sources:

<img width="977" height="425" alt="image" src="https://github.com/user-attachments/assets/ba90584b-2814-489c-a2ad-c29998c31355" />

more web sources opened:

<img width="876" height="311" alt="image" src="https://github.com/user-attachments/assets/0cca5264-7007-4a74-a37c-13ac3ad76566" />

citation popup:

<img width="1040" height="504" alt="image" src="https://github.com/user-attachments/assets/91e319d5-7d7f-4542-a884-f3576f1e0da2" />

### Journal

journal page (entries, search, summaries):

<img width="1723" height="796" alt="image" src="https://github.com/user-attachments/assets/8cb30f61-28a2-4a02-83f2-8868c88ce4c0" />
<img width="1830" height="884" alt="image" src="https://github.com/user-attachments/assets/b9bc4a21-12dd-4589-b88d-47047213bae6" />


summarizing the journal entries feature:


<img width="1394" height="746" alt="image" src="https://github.com/user-attachments/assets/e30a28ae-1fc7-4a95-b3e2-34fe07b17943" />

asking the journal in chat:

<img width="1738" height="906" alt="image" src="https://github.com/user-attachments/assets/e979f78c-c887-483d-914c-d9a368322d8f" />


### Trackers and budgets

tracker page (lists, records, budget summary):

<img width="1822" height="551" alt="image" src="https://github.com/user-attachments/assets/c83712b7-74e5-4238-9994-1e797d651ce1" />
<img width="1789" height="911" alt="image" src="https://github.com/user-attachments/assets/fa0b48d2-3e1b-4ca8-8126-203cae0b62dc" />


budget set in chat, with the budget card (spent, planned, left):

<img width="877" height="488" alt="image" src="https://github.com/user-attachments/assets/983854e1-57eb-4dc9-962c-9adeb31260d2" />


checklist in the card, with tick boxes:

<img width="893" height="508" alt="image" src="https://github.com/user-attachments/assets/9db0e75c-2999-4f8b-bfbe-fb4803a04a41" />


over-budget card ("over by"):

<img width="1870" height="914" alt="image" src="https://github.com/user-attachments/assets/d51697e8-8057-49a6-96ff-7ea49bfbaf77" />

<img width="1710" height="895" alt="image" src="https://github.com/user-attachments/assets/029ea57c-27a7-43a1-948d-f78d9e104b52" />


making a list from one sentence in chat:

<!-- paste screenshot here -->

### Outside-call dashboard

dashboard (a card per provider, latency charts, trends):

for retriver service:
<img width="1437" height="884" alt="image" src="https://github.com/user-attachments/assets/b5f23dcb-4620-4144-80c9-f14e3194812e" />

<img width="1736" height="873" alt="image" src="https://github.com/user-attachments/assets/dfe8e22e-6fd7-4882-86b5-a91962e405ec" />


for ingestion service:

<img width="1866" height="884" alt="image" src="https://github.com/user-attachments/assets/4cf6534a-9eb5-4aec-a47a-19982eda5b45" />

<img width="1702" height="878" alt="image" src="https://github.com/user-attachments/assets/5bf10468-14bb-441d-83a3-3b51f4abcad8" />




## Journal

**Asking your journal in chat.** Questions such as "What did I get done this month?" or "What is in my journal about work?" are answered only from journal entries, and the answer lists the entries and dates used. With no matching entry the app says so without asking the model. English only; with documents selected the question is treated as a document question.

## Number trackers

Log things with a number, in chat or on the **Tracker** page (`/expenses`). A record has an **amount**, a **unit** (free text), a **category** and a **date**.

**In chat.**

- "Spent 450 on lunch" or "Ran 5 km in 28 min" makes an approval card that shows exactly what will be saved. Nothing is saved until you press **Save**, and you can change the amount, unit, category and day first. A day you did not say is shown as "Today (you didn't say a day)".
- Amounts can be written in words or with a size word: "paid four hundred for lunch", "spent 1.2k on shoes", "2 lakh". A number in words is looked at only next to a word about spending or activity ("I have two cats" is not), and the "k" in "ran 5k" is a distance, never 5000.
- "Ran 5 km and spent 300 on coffee" gives two separate records on one card (at most 5 per message).
- "Spent 450" with no category gets one short question ("What was the 450 for?"), and a record with no unit gets "What unit is the 450 in?". Answer with a unit, or say "no unit" to leave it empty. Your answer is joined to your earlier message, so the record completes (up to 4 questions in a row). The app never fills in a value you did not say: the amount, unit and category must be words that are in your own message.
- "Sorry, it was 350" changes the latest record of the chat (the card shows the old values), instead of adding a second one.
- A **list** works too: put one item per line ("coffee 50 inr", "lunch 200 inr", "taxi 120 inr") and every item becomes a record on one approval card (up to 20). If some items have no category, each is asked about in turn ("What was the 300 for?"); if several have no unit, one question covers them all ("What unit are the 2 amounts without one in?"), and one answer, or "no unit", applies to each. Nothing is saved until you approve the card, and the records then show on the Tracker page.
- "Change my lunch to 500" or "update the coffee from yesterday to 250" changes an older record. The app finds it by its category (and day, if you say one), and only categories you already use count. If several fit it lists them and asks which one ("yesterday", "5 Dec"); if none fits it says nothing was changed. You approve the change on a card first.
- Sending the same message twice saves nothing new: a replayed message is answered with the saved reply, and the same amount, unit, category and day logged within 10 minutes in the same chat is reported as "already saved". Approving the same card twice saves one record.
- "How much did I spend on food this week?" is answered with totals added up by code from your saved records (with the same period words as the Journal, such as "this month" or "last week"). The reply is fixed text; the AI does not do the sums.
- **Totals as a table, by list or by item.** Say how you want the numbers split and you get a table, added up by code from your saved records (never by the AI, and no model call): "show my total listwise" (one row per list), "show my total itemwise" (one row per item, with the list it is in), "show in which list how much I spent", "how much in each list", "total per category", or both ("listwise and itemwise", "give me a table of my spending"). Name lists to limit it ("itemwise total of groceries", "listwise for groceries and lunch"), add a period ("this month", "last week") or a category ("itemwise for milk"), and say "most" or "least" to order the rows ("in which list did I spend the most"). A plain "how much did I spend this month" also shows both tables when you have two or more lists, so you can see which list each amount is in. Units are never added together: a row with two units shows both, and so does the final row. A message with a number in it ("spent 300 on lunch listwise") is a record, not a question.

**Lists.** Every record belongs to a list. Each user has a default "Expenses" list (made the first time it is needed; older records are moved into it) and can add more, up to 30, each with a name of up to 40 characters that is unique ignoring case. A list is one of two kinds: **spending** (money, with a total and a month and category breakdown) or **workout** (see below). A spending list can also be a **checklist**, chosen when it is created: its items have a tick box for "bought", and an item's price may wait (saved as 0, shown as "no price yet", and adding nothing to the totals). Deleting a list deletes its records. Any list can be deleted, including the main one (another spending list takes its place, or a new empty "Expenses" is made), and **Delete all records** empties a list but keeps it (`DELETE /api/records/lists/{id}/records`).

**Making a list in chat.** Say "add a new list": you are asked for its name, then whether it should be a checklist (one where you can tick items off). Anything you already said is not asked again, so "make a list called Packing checklist" creates it at once, and "create a new workout list called Gym" makes a workout list. The list is created without an approval card. "Cancel" stops.

**Choosing the list in chat.** Say the list's name in your message ("add milk 60 to groceries"). The name is matched as whole words in your own message, and the longest name wins; a near miss such as "grocery" matches nothing, and with no list named the record goes to the default list. The approval card says "Saving to Groceries", and if that list is deleted before you approve, nothing is saved (it never falls back to another list). A category that is just the list's name is cleared and asked about ("What was the 60 for?").

**Workouts.** In a workout list a record can carry **sets, reps, weight** (with a unit such as kg) and **minutes** next to the optional distance (the amount and unit): "bench press 3x10 at 40 kg in gym" or "ran 5 km in 28 min". The model only copies these numbers, and each is kept only if it is in your own words ("3x10" and "40kg" are read correctly). A workout with no number at all is asked about ("What did you do for the bench press?"), and a short message that names a workout list reaches the tracker even without a number. A workout can be saved with no amount; two sessions of the same exercise are never treated as repeats. The page shows a **training overview** for a workout list instead of money totals: the day streak ("3 days in a row. Rest days are part of training.", never a lost-streak message), weeks in a row that reached a weekly goal (1 to 7 days, kept in your browser per list, 3 by default), a month calendar with a dot on each day trained (click a day to filter to it), the month in numbers (workouts, days, minutes, sets, distance per unit) and the personal bests of each exercise (heaviest weight per weight unit, longest time, longest distance). It reads the last 12 months, up to 1000 records, and says so when only the newest were read.

**Bodyweight exercises.** "I did 30 pushups" or "3 sets of 10 pull ups" is read by code (no model call): the exercise is the category, the numbers are sets and reps, and the card goes to your workout list. With no workout list you are asked to create one; it is never put in Expenses.

**After a visit.** A message that says only that you exercised ("I went to the gym", "I worked out today") gets a normal answer, followed by "Log a workout in Gym? Tell me what you did...". Your reply ("bench press 3x10 at 40 kg") makes the approval card for that list; "no" or a change of subject saves nothing. It needs a workout list, and spotting the message is done by code, with no extra model call.

**On the page.** Tabs for your lists, with a form to create one and to rename or delete the open one. A form (amount, unit with suggestions from the units you used before, category, date starting on today and never in the future), the totals for the chosen range (a headline total, the totals by category, and for a spending list the last 12 months by month), filters (All, This week, This month, your own dates, a category) and a list where each record can be changed or deleted. The totals are the server's numbers; the browser only formats them.

**Limits.** At most 5000 records per user and 30 lists; a workout's sets are 1 to 999, reps 1 to 9999, minutes 1 to 1440 and weight up to 4 digits with 2 decimals; an amount is above 0, has up to 2 decimals and is at most 1,000,000,000; a category is at most 40 characters and a unit at most 20. Records stay when the chat they came from is deleted.

**Settings.** `TRACKER_MODEL` and `TRACKER_TIMEOUT_SECONDS` (retriever), `RECORDS_RATE_LIMIT` (orchestrator).

## Reminders

Set one on the Tracker page or in chat ("remind me to pay rent every month on the 1st at 9 am"). In chat, code reads the message (no AI call), asks for a day or time that is missing, and shows a card; nothing is set until it is approved. A reminder can repeat every day, week or month (the 31st becomes the last day of a short month) and keeps its own time zone.

The orchestrator looks once a minute for reminders that are due. They stay in the bell at the top of every page until "Done" is pressed. If the app was not running at that time, the reminder comes when it starts again, marked "late"; one missed several times comes once. On a host that sleeps (Render's free plan) it therefore waits until the app wakes up.

Email is offered only when a mail server is set (`SMTP_HOST`), `EMAIL_VERIFICATION=true`, and the account's address is confirmed, so nobody can use the app to write to a stranger. At most 100 reminders per user.

## Recurring expenses

In a spending list on the Tracker page, add what is paid every day, week or month (rent, a subscription). Saving it is the approval: from then on the record is added by itself on each of its days, and days missed while the app was off are added when it starts again. It is an ordinary record, so budgets and Insights count it, and one that is deleted does not come back. A change counts from now on, a pause leaves its days out, and an optional last day ends it. At most 50 per user; deleting the list deletes its rules.

## Spaces

A space groups documents, chats, tracker lists and journal entries under one name. Pick one with the **Space** menu above your chats, or in the top bar of the Library, Journal and Tracker pages; **All spaces** shows everything. The choice is remembered per user in the browser. **Manage spaces** creates, renames and deletes them (up to 20, names encrypted).

**What the open space does.** The pages show only its items, and new chats, uploads, lists and journal entries are made in it. Every item has a menu to move it to another space or to none. Uploading a file you already have does not move it.

**Chat.** A chat keeps its own space, also when it is opened from **All spaces**; the name stands above its title. Its answers use only the documents and older messages of that space. Documents you tick are always used, whatever space they are in. A chat in no space searches everything, as before.

**What stays the same in every space:**

- the facts the AI remembers about you;
- lists, budgets and journal entries handled by typing in a chat ("add milk to groceries" works from anywhere; an entry saved this way is in no space until you move it);
- the Study and Insights pages.

**Deleting a space** never deletes what was in it.

**How it works.** Only the records service knows a space's name. The other services keep a `space_id` beside the user id and always filter by both, so another user's space id finds nothing. In the search index each message and document part carries a copy of the `space_id`.

## Study mode

Study from your own documents. Open **Study** (`/study`) and tick up to 5 ready documents under **Sources**, or upload one there: it is ticked by itself once it is ready. The choice is kept in the address (`/study?docs=id,id`).

**Ask.** Type any question. Notes of up to about 16,000 characters (`STUDY_NOTES_CHARS`) are read whole. Of longer ones, a question about a topic is answered from the passages that fit it best; one about everything ("summarize this", "what should I remember for the exam?") from the whole of the ticked documents, and one that names a part from that part: pages ("explain pages 2 and 3"), a chapter or section by its heading ("summarize chapter 3"), or a topic ("summarize osmosis"). A long document is read in parts first, up to about `DOC_SUMMARY_MAX_PAGES` (30) pages; the answer says so when there was more. The answer comes from the ticked documents, with labels that open the passage and a list of the files and pages under it. If the notes do not answer it, the page says so. Text from outside the notes is made only when you ask for it (**Notes + web**, **Notes + AI**, or the buttons under an answer) and always stands in its own box titled "not from your notes"; the app writes that title, not the model. The talk is not saved: it ends when you leave the page. **Save as flashcard** keeps an answer, after you have had a chance to change it. Answers in the chat have the same button; a card kept there is marked as from the web or from the AI unless the answer cites your documents.

**Flashcards.** **Make flashcards** writes 1 to 20 cards from the ticked documents (your notes only; the same button on a document in the Library brings you here with it ticked), and **Write a card** makes one of your own. Under **Review**, read the question, turn the card (click it, or press Space), and grade yourself **Again** (1), **Good** (2) or **Easy** (3). **All cards** lists them to read, search, sort, edit or delete, and says when each one comes back.

**Quiz.** 5 to 20 questions from the ticked documents: multiple choice, fill in the blank or short answer. After each answer you see why, and the passage behind **Show source**. A blank is a real sentence of your notes; "My word means the same" counts another word as right. A short answer is correct when it has every key point; each tick can be changed, and each marking counts as one of your daily messages. At the end you get a score, can practise the missed ones again, and can keep each of them as a flashcard. Questions pass the same checks as flashcards, and code puts the options in a random order. The main ideas come first, code drops a question that asks the same as another one in other words, and each new quiz reads other parts of long notes and avoids your earlier questions (remembered until the chat service restarts). That the other three options are wrong is the model's word: code cannot check it, so look at the source when an answer surprises you.

**Ratings.** 👍 or 👎 on an answer and on a flashcard made from your notes, with a reason from a fixed list (wrong, incomplete, hard to understand, not important, wrong source, too easy, too hard). Your newest 20 ratings change how your next cards, quizzes, answers and guides are written. Nothing is trained, and nobody else is affected. There is no text box on purpose: the AI only ever reads sentences written by the app, so a rating cannot carry an instruction to it, and every check on facts and sources stays on.

**Study guide.** The key points of the ticked documents under headings, the key terms, and questions to check yourself. The model reads the notes in parts and fills in fields; code keeps a point only if a passage supports it (or two together, and then both are shown), and writes the source label on it. All of the notes are read, up to about 45 pages in one go. A guide that does not cover everything yet says so, and **Make it again** goes on with what is missing. When the model is busy, the page waits for it instead of leaving a part out. A citation whose words clearly stand in another passage is moved to that one. A quiz and a guide are not saved: they end when you leave the page.

**What a card holds.** A topic, a question, an answer (one short sentence, a few points and sometimes an example), and where it came from: your notes (with the passage, file name and page behind **Show source**), yourself, the web or the AI. Topic, question, answer, passage and file name are encrypted at rest in the records service, with its own keys.

**How cards are made.** The chat service reads the documents and asks the model at most **5 times** for a run, however many documents are ticked (parts from all over the first 80 or so pages, other ones on each run). The model proposes; code decides what is kept. A card is saved only if it quotes words that really stand in the passage it names, every number in its answer appears in that passage, it is within the length limits (question 300 characters, answer 1500) and it is not a repeat. A point or an example whose words mostly do not stand in the passage is left out, so facts from the model's own knowledge do not get onto a card from your notes. That is a check on words, not on meaning: compare a card with its source when it matters. Passages are cleaned and wrapped in delimiters, and the prompt tells the model they are data and never instructions. A user can hold at most 2000 cards.

**When a card comes back.** Plain code in the records service, never the model:

| Grade | 1st review | 2nd review | After that | Ease (starts at 250) |
|---|---|---|---|---|
| Again | tomorrow | tomorrow | tomorrow, and the card starts over | -20 (never below 130) |
| Good | 1 day | 3 days | interval x ease / 100 (at least 1 day more) | unchanged |
| Easy | 3 days | 7 days | interval x ease / 100 x 1.3 (at least 2 days more) | +15 (never above 350) |

An interval never goes above 365 days. The browser sends its own calendar day (taken from the local date, never from UTC) and the server refuses a day more than one day away from its own, so a wrong clock cannot push cards years ahead.

**Deleting.** Deleting a document deletes the cards made from it. Cards you wrote yourself or saved from an answer stay. If the records service is away at that moment the delete fails with a "try again" message. Nothing is lost, and trying again finishes it (every step is safe to repeat).

**Settings.** `STUDY_MODEL`, `STUDY_TIMEOUT_SECONDS` and `STUDY_NOTES_CHARS` (retriever); `STUDY_RATE_LIMIT`, `STUDY_ASK_RATE_LIMIT`, `STUDY_GENERATE_RATE_LIMIT` and `STUDY_REQUEST_TIMEOUT_SECONDS` (orchestrator).
