import type { RecurringDraft, RecurringRule } from "./services/recurring";
import { remindersChanged, type Reminder, type ReminderDraft, type Reminders } from "./services/reminders";
import type { RatedKind, Rating, RatingReason } from "./services/studyRating";
import type { QualityQuestion, QualityReport, QualityRun, QualityRunDetail, Review } from "./services/quality";
import type { ServiceAnswer } from "./services/systemMetrics";
import { API_BASE_URL } from "./config";
import { trackerChanged } from "./services/trackerChanges";
import type {
  AdminUsers,
  Invite,
  SecurityEvent,
  SignedInDevice,
  BudgetCardData,
  BudgetTickResult,
  DocumentInfo,
  ExpenseRecord,
  ExpenseTotal,
  TrackerList,
  Fact,
  FactProposal, ReminderResult,
  Memory,
  Page,
  ServerConversation,
  ServerDocument,
  ServerMessage,
  Space,
  JournalDay,
  JournalEntry,
  JournalList,
  JournalSummaryResult,
  GenerateResult,
  QuizKind,
  QuizQuestion,
  RetrievedMessage,
  StudyAnswer,
  StudyCard,
  StudyCardText,
  StudyCounts,
  StudyExtra,
  StudyGrade,
  StudyGuide,
  StudyOrigin,
  StudyTopic,
} from "./types";

export interface HealthResponse {
  status: string;
}

export interface MeResponse {
  user_id: string;
  username: string;
  email: string;
  is_admin?: boolean;
  must_change_password?: boolean;
  email_unverified?: boolean;
}

// Thrown when the server says we are not logged in (HTTP 401)
export class UnauthorizedError extends Error {
  constructor() {
    super("Not logged in.");
  }
}

// Thrown when a chat does not exist for this user (HTTP 404)
export class NotFoundError extends Error {
  constructor() {
    super("Not found.");
  }
}

// Shared GET helper for the cookie-protected endpoints
async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(API_BASE_URL + path, {
    credentials: "include",
    headers: { Accept: "application/json" },
  });
  if (response.status === 401) throw new UnauthorizedError();
  if (response.status === 404) throw new NotFoundError();
  if (!response.ok) throw new Error("HTTP " + response.status);
  return (await response.json()) as T;
}

function pageQuery(cursor?: string | null, limit?: number, spaceId?: string | null): string {
  const params = new URLSearchParams();
  if (limit) params.set("limit", String(limit));
  if (cursor) params.set("cursor", cursor);
  if (spaceId) params.set("space_id", spaceId);
  const text = params.toString();
  return text ? "?" + text : "";
}

export async function getHealth(): Promise<HealthResponse> {
  const response = await fetch(API_BASE_URL + "/api/health", {
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    throw new Error("Health check returned HTTP " + response.status);
  }
  return (await response.json()) as HealthResponse;
}

// Asks the server who is logged in (uses the session cookie)
export async function getMe(): Promise<MeResponse> {
  return getJson<MeResponse>("/api/me");
}

// ---- Reminders ----

export const getReminders = () => getJson<Reminders>("/api/reminders");

// The id is made by the caller, so a save that is sent again cannot add a second one
export async function saveReminder(id: string, draft: ReminderDraft): Promise<Reminder> {
  return (await sendJson<Reminder>("PUT", "/api/reminders/" + encodeURIComponent(id), draft))!;
}

export async function deleteReminder(id: string): Promise<void> {
  await sendJson("DELETE", "/api/reminders/" + encodeURIComponent(id));
}

// The time that was seen goes along: if it went off again meanwhile, that one stays in the bell
export async function seeReminder(id: string, dueAt: string): Promise<void> {
  await sendJson("POST", "/api/reminders/" + encodeURIComponent(id) + "/seen", { due_at: dueAt });
}

// ---- Recurring expenses ----

export const getRecurring = async () => (await getJson<{ rules: RecurringRule[] }>("/api/recurring")).rules;

// Adds a rule under an id made by the caller, or changes it from now on. One that is due today adds its record at once.
export async function saveRecurring(id: string, draft: RecurringDraft): Promise<RecurringRule> {
  const saved = (await sendJson<RecurringRule>("PUT", "/api/recurring/" + encodeURIComponent(id), draft))!;
  trackerChanged();

  return saved;
}

export async function deleteRecurring(id: string): Promise<void> {
  await sendJson("DELETE", "/api/recurring/" + encodeURIComponent(id));
}

// ---- Spaces ----

export async function getSpaces(): Promise<Space[]> {
  return (await getJson<{ spaces: Space[] }>("/api/spaces")).spaces;
}

export async function createSpace(name: string): Promise<Space> {
  return (await sendJson<Space>("POST", "/api/spaces", { name }))!;
}

export async function renameSpace(id: string, name: string): Promise<Space> {
  return (await sendJson<Space>("PATCH", "/api/spaces/" + encodeURIComponent(id), { name }))!;
}

// What was in it stays, in no space
export async function deleteSpace(id: string): Promise<void> {
  await sendJson("DELETE", "/api/spaces/" + encodeURIComponent(id));
}

// Puts an item in a space, or in none (null)
const moveItem = (path: string) => async (id: string, spaceId: string | null): Promise<void> => {
  await sendJson("PUT", path + encodeURIComponent(id) + "/space", { space_id: spaceId });
};

export const moveConversation = moveItem("/api/conversations/");
export const moveDocument = moveItem("/api/documents/");
export const moveTrackerList = moveItem("/api/records/lists/");
export const moveJournalEntry = moveItem("/api/journal/");

// One page of the user's chats, or of one space's, most recently active first
export function getConversations(
  cursor?: string | null,
  limit?: number,
  spaceId?: string | null,
): Promise<Page<ServerConversation>> {
  return getJson("/api/conversations" + pageQuery(cursor, limit, spaceId));
}

// One page of a chat's messages. No cursor = the latest page.
// Each page is oldest-first; next_cursor leads to OLDER messages.
export function getMessages(
  conversationId: string,
  cursor?: string | null,
  limit?: number,
): Promise<Page<ServerMessage>> {
  return getJson(
    "/api/conversations/" +
      encodeURIComponent(conversationId) +
      "/messages" +
      pageQuery(cursor, limit),
  );
}

// Changes the password of the signed-in user. The server ends every other session and gives this
// browser a new one. A wrong current password is a plain error with the server's own words (it is
// not a 401: the user is signed in), so the caller can show it.
export async function changePassword(
  currentPassword: string,
  newPassword: string,
): Promise<{ signedOutDevices: number }> {
  const response = await fetch(API_BASE_URL + "/api/change-password", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
  });

  if (response.status === 401) throw new UnauthorizedError();

  if (!response.ok) {
    let detail = "";
    try {
      const body = (await response.json()) as { detail?: unknown };
      // a 422 from the server's own checks holds a list; only a plain sentence is shown
      detail = typeof body.detail === "string" ? body.detail : "";
    } catch {
      // not JSON
    }
    throw new Error(detail || "The password could not be changed (HTTP " + response.status + ").");
  }

  const body = (await response.json()) as { signed_out_other_devices?: number };
  return { signedOutDevices: body.signed_out_other_devices ?? 0 };
}

// ---------- Forgot password (no login needed) ----------

// Asks for an email with a one-time link. The answer is the same whether or not the address has an
// account, so the page can say nothing more than what the server says.
export async function forgotPassword(email: string): Promise<string> {
  const body = await sendJson<{ message: string }>("POST", "/api/forgot-password", { email });
  return body?.message ?? "";
}

// Chooses the new password with the secret from the emailed link. The link works once.
export async function resetPassword(token: string, newPassword: string): Promise<string> {
  const body = await sendJson<{ message: string }>("POST", "/api/reset-password", {
    token,
    new_password: newPassword,
  });
  return body?.message ?? "";
}

// ---------- Confirming the email address ----------

// Spends the secret from the emailed link. No login needed.
export async function verifyEmail(token: string): Promise<string> {
  return (await sendJson<{ message: string }>("POST", "/api/verify-email", { token }))?.message ?? "";
}

// Asks for a new link, sent to the signed-in user's own address
export async function resendVerification(): Promise<string> {
  return (await sendJson<{ message: string }>("POST", "/api/verify-email/resend"))?.message ?? "";
}

// ---------- Signed-in devices and security history ----------

export async function getDevices(): Promise<SignedInDevice[]> {
  type Row = { id: string; device: string; signed_in: string; last_used: string; current: boolean };
  const { devices } = await getJson<{ devices: Row[] }>("/api/account/devices");

  return devices.map((row) => ({
    id: row.id, device: row.device, signedIn: row.signed_in, lastUsed: row.last_used, current: row.current,
  }));
}

export async function endDevice(id: string): Promise<void> {
  await sendJson("DELETE", "/api/account/devices/" + encodeURIComponent(id));
}

export async function endOtherDevices(): Promise<void> {
  await sendJson("POST", "/api/account/devices/end-others");
}

export async function getSecurityEvents(): Promise<SecurityEvent[]> {
  return (await getJson<{ events: SecurityEvent[] }>("/api/account/security-events")).events;
}

// Everything the user has, as one ZIP. The server asks for the password again.
export async function downloadMyData(password: string): Promise<Blob> {
  const response = await fetch(API_BASE_URL + "/api/account/export", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json", Accept: "application/zip, application/json" },
    body: JSON.stringify({ password }),
  });

  if (response.status === 401) throw new UnauthorizedError();

  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    throw new Error(typeof body?.detail === "string" ? body.detail : "Your data could not be downloaded (HTTP " + response.status + ").");
  }

  return response.blob(); // fails when the connection breaks, so half a file is never saved
}

// For good. The server asks for the password and the typed word again.
export async function deleteAccount(password: string): Promise<void> {
  const response = await fetch(API_BASE_URL + "/api/account/delete", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({ password, confirm: "DELETE" }),
  });

  if (response.status === 401) throw new UnauthorizedError();

  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    throw new Error(typeof body?.detail === "string" ? body.detail : "The account could not be deleted (HTTP " + response.status + ").");
  }
}

// ---------- Administrator (accounts granted with make_admin.py; anyone else gets a 404) ----------

interface ServerAdminUser {
  id: string;
  username: string;
  email: string;
  is_admin: boolean;
  is_blocked: boolean;
  must_change_password: boolean;
  messages_today: number;
  open_sessions: number;
}

export async function getAdminUsers(): Promise<AdminUsers> {
  const body = await getJson<{ total: number; daily_limit: number; users: ServerAdminUser[] }>("/api/admin/users");

  return {
    total: body.total,
    dailyLimit: body.daily_limit,
    users: body.users.map((user) => ({
      id: user.id,
      username: user.username,
      email: user.email,
      isAdmin: user.is_admin,
      isBlocked: user.is_blocked,
      mustChangePassword: user.must_change_password,
      messagesToday: user.messages_today,
      openSessions: user.open_sessions,
    })),
  };
}

interface ServerInvite {
  id: string;
  email: string;
  expires_at: string;
}

// Personal invites that nobody has used yet
export async function getInvites(): Promise<Invite[]> {
  const body = await getJson<{ invites: ServerInvite[] }>("/api/admin/invites");
  return body.invites.map((one) => ({ id: one.id, email: one.email, expiresAt: one.expires_at }));
}

// The link is in this answer only
export async function createInvite(email: string): Promise<{ email: string; link: string }> {
  return (await sendJson<{ email: string; link: string }>("POST", "/api/admin/invites", { email }))!;
}

export async function cancelInvite(id: string): Promise<void> {
  await sendJson("DELETE", "/api/admin/invites/" + encodeURIComponent(id));
}

// The numbers of every service, asked by the server
export async function getSystemMetrics(): Promise<ServiceAnswer[]> {
  return (await getJson<{ services: ServiceAnswer[] }>("/api/admin/metrics")).services;
}

// Test runs of the answers about documents (invented questions only), newest first
export async function getQualityRuns(): Promise<QualityRun[]> {
  return (await getJson<{ runs: QualityRun[] }>("/api/admin/quality")).runs;
}

export function getQualityRun(id: string): Promise<QualityRunDetail> {
  return getJson<QualityRunDetail>("/api/admin/quality/" + encodeURIComponent(id));
}

const reportPath = (id: string) => "/api/admin/quality/" + encodeURIComponent(id) + "/report";

export function getQualityReport(id: string): Promise<QualityReport> {
  return getJson<QualityReport>(reportPath(id));
}

export async function downloadQualityReport(id: string): Promise<Blob> {
  const response = await fetch(API_BASE_URL + reportPath(id) + ".pdf", { credentials: "include" });

  if (response.status === 401) throw new UnauthorizedError();
  if (!response.ok) throw new Error("The report could not be made (HTTP " + response.status + ").");

  return response.blob();
}

// The answer comes back with the AI judge's scores, which are hidden until then
export async function saveQualityReview(run: string, question: string, review: Review): Promise<QualityQuestion> {
  const path = "/api/admin/quality/" + encodeURIComponent(run) + "/questions/" + encodeURIComponent(question) + "/review";
  return (await sendJson<QualityQuestion>("PUT", path, review))!;
}

const adminPath = (id: string, action: string) => "/api/admin/users/" + encodeURIComponent(id) + "/" + action;

export async function blockUser(id: string): Promise<void> {
  await sendJson("POST", adminPath(id, "block"));
}

export async function unblockUser(id: string): Promise<void> {
  await sendJson("POST", adminPath(id, "unblock"));
}

// The temporary password is in this reply only: the server keeps no copy of it in readable form
export async function resetUserPassword(id: string): Promise<string> {
  const body = await sendJson<{ temporary_password: string }>("POST", adminPath(id, "reset-password"));
  return body?.temporary_password ?? "";
}

// Ends the session on the server and clears the cookie
export async function logoutRequest(): Promise<void> {
  await fetch(API_BASE_URL + "/api/logout", {
    method: "POST",
    credentials: "include",
  });
}


// ---- Documents -------------------------------------------------------

function toDocument(item: ServerDocument): DocumentInfo {
  return {
    id: item.id,
    filename: item.filename,
    status: item.status,
    stage: item.stage ?? undefined,
    error: item.error ?? undefined,
    chunkCount: item.chunk_count ?? undefined,
    sizeBytes: item.size_bytes ?? undefined,
    hasOriginal: item.has_original || undefined,
    scanned: item.scanned || undefined,
    skippedPages: item.chunking?.ocr_skipped_pages || undefined,
    createdAt: item.created_at ?? new Date(0).toISOString(),
    spaceId: item.space_id || null,
  };
}

// Turns a failed response into an Error. The server explains itself in
// {"detail": "..."}; that text is meant for the user ("File is larger than ...").
async function documentError(response: Response): Promise<Error> {
  if (response.status === 401) return new UnauthorizedError();
  if (response.status === 404) return new NotFoundError();

  let detail = "";

  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") detail = body.detail;
  } catch {
    // not JSON: use the generic text below
  }

  return new Error(detail || "HTTP " + response.status);
}

// All of the user's documents (the server answers with a plain list, so a page picks out its space itself)
export async function getDocuments(): Promise<DocumentInfo[]> {
  const list = await getJson<ServerDocument[]>("/api/documents");
  return list.map(toDocument);
}

// Sends the file with XMLHttpRequest, because fetch cannot report how much of
// the upload has gone out. Answers like fetch: a Response, or a TypeError when
// the network fails.
function postWithProgress(
  path: string,
  form: FormData,
  onProgress: (fraction: number) => void,
): Promise<Response> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", API_BASE_URL + path);
    request.withCredentials = true;

    request.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total > 0) {
        onProgress(Math.min(event.loaded / event.total, 1));
      }
    };
    request.onload = () =>
      resolve(new Response(request.responseText, { status: request.status }));
    request.onerror = () => reject(new TypeError("Network error"));
    request.onabort = () => reject(new TypeError("Upload cancelled"));

    request.send(form);
  });
}

// Sends one file. The browser adds the multipart header and Content-Length.
// `onProgress` gets 0 to 1 while the bytes go out.
export async function uploadDocument(
  file: File,
  onProgress?: (fraction: number) => void,
  spaceId?: string | null,
): Promise<DocumentInfo> {
  const path = "/api/documents" + pageQuery(null, undefined, spaceId);
  const form = new FormData();
  form.append("file", file);

  const response = onProgress
    ? await postWithProgress(path, form, onProgress)
    : await fetch(API_BASE_URL + path, {
        method: "POST",
        credentials: "include",
        body: form,
      });

  if (!response.ok) throw await documentError(response);

  return toDocument((await response.json()) as ServerDocument);
}

export async function fetchOriginal(id: string): Promise<Blob> {
  const response = await fetch(
    API_BASE_URL + "/api/documents/" + encodeURIComponent(id) + "/file",
    { credentials: "include" },
  );

  if (response.status === 404) {
    throw new Error("The original file is not available.");
  }
  if (!response.ok) throw await documentError(response);

  return response.blob();
}

export async function deleteDocument(id: string): Promise<void> {
  const response = await fetch(
    API_BASE_URL + "/api/documents/" + encodeURIComponent(id),
    { method: "DELETE", credentials: "include" },
  );

  if (!response.ok) throw await documentError(response);
}

// Makes the AI forget a question and its answer, or remember them again.
// They stay in the chat either way.
export async function setMessageForgotten(
  conversationId: string,
  messageId: string,
  forgotten: boolean,
): Promise<void> {
  const response = await fetch(
    API_BASE_URL +
      "/api/conversations/" +
      encodeURIComponent(conversationId) +
      "/messages/" +
      encodeURIComponent(messageId) +
      "/forgotten",
    {
      method: "PUT",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ forgotten }),
    },
  );

  if (response.status === 401) throw new UnauthorizedError();
  if (response.status === 404) throw new NotFoundError();
  if (!response.ok) throw new Error("HTTP " + response.status);
}

// Starts a new chat from a summary of a long one. Asking again for the same
// chat returns the chat that was already started.
export async function continueConversation(
  conversationId: string,
): Promise<{ conversation_id: string; title: string }> {
  const response = await fetch(
    API_BASE_URL +
      "/api/conversations/" +
      encodeURIComponent(conversationId) +
      "/continue",
    { method: "POST", credentials: "include" },
  );

  if (response.status === 401) throw new UnauthorizedError();
  if (response.status === 404) throw new NotFoundError();
  if (!response.ok) throw new Error("HTTP " + response.status);

  return (await response.json()) as { conversation_id: string; title: string };
}

// Deletes a chat for good, including what the AI remembers from it.
// A chat the server does not have (404) counts as already deleted.
export async function deleteChat(conversationId: string): Promise<void> {
  const response = await fetch(
    API_BASE_URL + "/api/conversations/" + encodeURIComponent(conversationId),
    { method: "DELETE", credentials: "include" },
  );

  if (response.status === 401) throw new UnauthorizedError();
  if (!response.ok && response.status !== 404) {
    throw new Error("HTTP " + response.status);
  }
}

// One page of what the AI can remember, newest first
export function getMemories(cursor?: string | null): Promise<Page<Memory>> {
  return getJson("/api/memories" + pageQuery(cursor));
}

// The remembered exchanges related to a text
export async function searchMemories(text: string): Promise<Page<Memory>> {
  const response = await fetch(API_BASE_URL + "/api/memories/search", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text: text.slice(0, 4000) }),
  });

  if (response.status === 401) throw new UnauthorizedError();
  if (!response.ok) throw new Error("HTTP " + response.status);
  return (await response.json()) as Page<Memory>;
}

// ---------- Facts: what the AI knows about the user ----------

async function sendJson<T>(method: string, path: string, body?: unknown): Promise<T | null> {
  const response = await fetch(API_BASE_URL + path, {
    method,
    credentials: "include",
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });

  if (response.status === 401) throw new UnauthorizedError();
  if (response.status === 404) throw new NotFoundError();
  if (!response.ok) {
    let detail = "";
    try {
      detail = ((await response.json()) as { detail?: string }).detail ?? "";
    } catch {
      // not JSON
    }
    throw new Error(typeof detail === "string" && detail ? detail : "HTTP " + response.status);
  }
  const answer = response.status === 204 ? null : ((await response.json()) as T);
  // Saved, ticked, moved or deleted in the Tracker, or approved in the chat: open pages read it again
  if (/^\/api\/(records|budgets|facts\/proposals)\//.test(path)) trackerChanged();
  if (path.startsWith("/api/facts/proposals/")) remindersChanged();

  return answer;
}

export async function getFacts(): Promise<{ items: Fact[]; proposals: FactProposal[] }> {
  const body = await getJson<{ items: Fact[]; proposals?: FactProposal[] }>("/api/facts");
  return { items: body.items, proposals: body.proposals ?? [] };
}

// Approve (optionally reworded) or reject the facts proposed from a question.
// Returns the facts that were saved.
export async function resolveFactProposal(
  threadId: string,
  decisions: {
    list_id?: string;
    index: number; approve: boolean; text?: string; title?: string; date?: string;
    amount?: string; unit?: string; category?: string; // number records only
    sets?: string; reps?: string; weight?: string; weight_unit?: string; minutes?: string; // workouts only
    time?: string; // reminders only
  }[],
): Promise<{ remembered: string[]; journaled: number; recorded: number; cards: BudgetCardData[]; reminder?: ReminderResult }> {
  const body = await sendJson<{ remembered: string[]; journaled?: number; recorded?: number; cards?: BudgetCardData[]; reminded?: number; reminder_problem?: string }>(
    "POST",
    "/api/facts/proposals/" + encodeURIComponent(threadId),
    { decisions },
  );
  return {
    remembered: body?.remembered ?? [], journaled: body?.journaled ?? 0, recorded: body?.recorded ?? 0,
    cards: body?.cards ?? [],
    ...(body?.reminded || body?.reminder_problem
      ? { reminder: { saved: body.reminded ?? 0, problem: body.reminder_problem ?? "" } } : {}),
  };
}

// ---------- List budgets ----------

// Where a list's budget stands now. NotFoundError: no such list, or it has no budget.
export async function getBudget(listId: string): Promise<BudgetCardData> {
  return getJson<BudgetCardData>("/api/budgets/" + encodeURIComponent(listId));
}

// Tick or untick an item from its card in a chat. `amount` is what it cost; it is
// needed to tick an item that has no price yet.
export async function tickBudgetItem(
  recordId: string,
  body: { conversation_id: string; done: boolean; amount?: string; unit?: string },
): Promise<BudgetTickResult> {
  return (await sendJson<BudgetTickResult>("POST", "/api/budgets/items/" + encodeURIComponent(recordId), body))!;
}

export async function createFact(content: string): Promise<Fact> {
  return (await sendJson<Fact>("POST", "/api/facts", { content }))!;
}

export async function updateFact(id: string, content: string): Promise<Fact> {
  return (await sendJson<Fact>("PUT", "/api/facts/" + encodeURIComponent(id), { content }))!;
}

export async function deleteFact(id: string): Promise<void> {
  await sendJson("DELETE", "/api/facts/" + encodeURIComponent(id));
}

export async function deleteAllFacts(): Promise<void> {
  await sendJson("DELETE", "/api/facts");
}

// ---------- Journal ----------

interface ServerEntry {
  id: string;
  title: string;
  content: string;
  entry_date: string;
  mood?: number | null;
  tags?: string[];
  space_id?: string;
}

function toEntry(item: ServerEntry): JournalEntry {
  return {
    id: item.id, title: item.title, content: item.content, entryDate: item.entry_date,
    mood: item.mood ?? null, tags: item.tags ?? [], spaceId: item.space_id || null,
  };
}

const journalPath = (id: string) => "/api/journal/" + encodeURIComponent(id);

export async function getJournal(
  options: {
    query?: string; mode?: "keyword" | "topic"; from?: string; to?: string; limit?: number;
    mood?: number; tag?: string; spaceId?: string | null;
  },
): Promise<JournalList> {
  const params = new URLSearchParams();
  if (options.query) params.set("q", options.query);
  if (options.from) params.set("from", options.from);
  if (options.to) params.set("to", options.to);
  if (options.limit) params.set("limit", String(options.limit));
  if (options.mode === "topic") params.set("mode", "topic");
  if (options.mood) params.set("mood", String(options.mood));
  if (options.tag) params.set("tag", options.tag);
  if (options.spaceId) params.set("space_id", options.spaceId);

  const body = await getJson<{
    items: {
      id: string; title: string; entry_date: string; preview: string; content?: string;
      mood?: number | null; tags?: string[]; space_id?: string;
    }[];
    total: number;
    matched: number;
  }>("/api/journal?" + params.toString());

  return {
    total: body.total,
    matched: body.matched,
    items: body.items.map((item) => ({
      id: item.id, title: item.title, entryDate: item.entry_date, preview: item.preview,
      content: item.content, mood: item.mood ?? null, tags: item.tags ?? [], spaceId: item.space_id || null,
    })),
  };
}

export async function getJournalEntry(id: string): Promise<JournalEntry> {
  return toEntry(await getJson<ServerEntry>(journalPath(id)));
}

// Creates the entry, or changes it if it exists: saving twice never adds two. The space is only for a new entry:
// one that exists keeps its own.
export async function saveJournalEntry(
  id: string,
  entry: { title: string; content: string; entryDate: string; mood?: number | null; tags?: string[]; spaceId?: string | null },
): Promise<JournalEntry> {
  const saved = await sendJson<ServerEntry>("PUT", journalPath(id), {
    title: entry.title, content: entry.content, entry_date: entry.entryDate,
    mood: entry.mood || null, tags: entry.tags ?? [], ...(entry.spaceId ? { space_id: entry.spaceId } : {}),
  });
  return toEntry(saved as ServerEntry);
}

// Which days have entries, with how many and the day's average mood (no text)
export async function getJournalDays(from: string, to: string, spaceId?: string | null): Promise<JournalDay[]> {
  const body = await getJson<{ days: { date: string; count: number; mood?: number | null }[] }>(
    "/api/journal/days?" + new URLSearchParams({ from, to, ...(spaceId ? { space_id: spaceId } : {}) }).toString(),
  );
  return body.days.map((d) => ({ date: d.date, count: d.count, mood: d.mood ?? null }));
}

// Asks for a summary of one entry, or of the entries in some dates and on a topic
export async function summarizeJournal(
  scope: { entryId?: string; from?: string; to?: string; topic?: string; spaceId?: string | null },
): Promise<JournalSummaryResult> {
  const body = await sendJson<{
    text: string;
    used: { id: string; title: string; entry_date: string }[];
    matched: number;
  }>("POST", "/api/journal/summary", {
    entry_id: scope.entryId ?? "",
    date_from: scope.from || null,
    date_to: scope.to || null,
    topic: scope.topic ?? "",
    ...(scope.spaceId ? { space_id: scope.spaceId } : {}),
  });

  return {
    text: body?.text ?? "",
    used: (body?.used ?? []).map((e) => ({ id: e.id, title: e.title, entryDate: e.entry_date })),
    matched: body?.matched ?? 0,
  };
}

export async function deleteJournalEntry(id: string): Promise<void> {
  await sendJson("DELETE", journalPath(id));
}

// ---------- Tracker ----------

interface ServerRecord { id: string; amount: string; unit: string; category: string; entry_date: string; list_id?: string; done?: boolean
  sets?: number; reps?: number; weight?: string; weight_unit?: string; minutes?: number }

const toRecord = (r: ServerRecord): ExpenseRecord => ({
  id: r.id, amount: r.amount, unit: r.unit, category: r.category, entryDate: r.entry_date,
  ...(r.list_id ? { listId: r.list_id } : {}),
  ...(r.done ? { done: true } : {}),
  ...(r.sets ? { sets: r.sets } : {}),
  ...(r.reps ? { reps: r.reps } : {}),
  ...(r.weight ? { weight: r.weight } : {}),
  ...(r.weight_unit ? { weightUnit: r.weight_unit } : {}),
  ...(r.minutes ? { minutes: r.minutes } : {}),
});

function recordParams(
  options: { from?: string; to?: string; category?: string; limit?: number; listId?: string },
): string {
  const params = new URLSearchParams();
  if (options.from) params.set("from", options.from);
  if (options.to) params.set("to", options.to);
  if (options.category) params.set("category", options.category);
  if (options.limit) params.set("limit", String(options.limit));
  if (options.listId) params.set("list_id", options.listId);
  return params.toString();
}

export async function getRecords(
  options: { from?: string; to?: string; category?: string; limit?: number; listId?: string },
): Promise<{ items: ExpenseRecord[]; total: number; matched: number }> {
  const body = await getJson<{ items: ServerRecord[]; total: number; matched: number }>(
    "/api/records?" + recordParams(options),
  );
  return { items: body.items.map(toRecord), total: body.total, matched: body.matched };
}

// What type of spending each item is ("taxi" -> "Transport"). The model sees item names only, never an amount.
export async function getSpendingTypes(from: string, to: string): Promise<Record<string, string>> {
  return (await getJson<{ types: Record<string, string> }>("/api/records/types?" + new URLSearchParams({ from, to }))).types;
}

// Creates the record, or changes it if it exists: saving twice never adds two
export async function saveRecord(id: string, record: Omit<ExpenseRecord, "id">): Promise<ExpenseRecord> {
  const saved = await sendJson<ServerRecord>("PUT", "/api/records/" + encodeURIComponent(id), {
    amount: record.amount, unit: record.unit, category: record.category, entry_date: record.entryDate,
    ...(record.listId ? { list_id: record.listId } : {}),
    ...(record.sets ? { sets: record.sets } : {}),
    ...(record.reps ? { reps: record.reps } : {}),
    ...(record.weight ? { weight: record.weight } : {}),
    ...(record.weightUnit ? { weight_unit: record.weightUnit } : {}),
    ...(record.minutes ? { minutes: record.minutes } : {}),
  });
  return toRecord(saved as ServerRecord);
}

export async function deleteRecord(id: string): Promise<void> {
  await sendJson("DELETE", "/api/records/" + encodeURIComponent(id));
}

// Totals per category and unit, added up by the server from the saved records
export async function getRecordTotals(
  options: { from: string; to: string; category?: string; listId?: string },
): Promise<ExpenseTotal[]> {
  const body = await getJson<{ totals: ExpenseTotal[] }>("/api/records/totals?" + recordParams(options));
  return body.totals;
}

// ---------- Tracker lists (Groceries, Workouts, ...) ----------

interface ServerList { id: string; name: string; kind: TrackerList["kind"]; is_default: boolean; count: number; checklist?: boolean; space_id?: string }

const toList = (l: ServerList): TrackerList => ({
  id: l.id, name: l.name, kind: l.kind, isDefault: l.is_default, count: l.count, checklist: !!l.checklist,
  spaceId: l.space_id || null,
});

export async function getTrackerLists(): Promise<TrackerList[]> {
  return (await getJson<{ lists: ServerList[] }>("/api/records/lists")).lists.map(toList);
}

export async function createTrackerList(
  name: string, kind: TrackerList["kind"], checklist = false, spaceId?: string | null,
): Promise<TrackerList> {
  return toList((await sendJson<ServerList>("POST", "/api/records/lists", {
    name, kind, ...(checklist ? { checklist: true } : {}), ...(spaceId ? { space_id: spaceId } : {}),
  }))!);
}

// Tick a checklist item off (bought) or back on
export async function setRecordDone(id: string, done: boolean): Promise<ExpenseRecord> {
  return toRecord((await sendJson<ServerRecord>("PUT", "/api/records/" + encodeURIComponent(id) + "/done", { done }))!);
}

export async function renameTrackerList(id: string, name: string): Promise<TrackerList> {
  return toList((await sendJson<ServerList>("PATCH", "/api/records/lists/" + encodeURIComponent(id), { name }))!);
}

// Deletes the list and its records
export async function deleteTrackerList(id: string): Promise<void> {
  await sendJson("DELETE", "/api/records/lists/" + encodeURIComponent(id));
}

export async function clearTrackerList(id: string): Promise<void> {
  await sendJson("DELETE", "/api/records/lists/" + encodeURIComponent(id) + "/records");
}

export async function getRecordUnits(): Promise<string[]> {
  return (await getJson<{ units: string[] }>("/api/records/units")).units;
}

// ---- Study mode ----

interface ServerStudyCard {
  id: string;
  document_id: string;
  source_name: string;
  chunk_index: number;
  page: number | null;
  passage: string;
  question: string;
  answer: string;
  topic: string;
  origin: StudyOrigin;
  due_on: string;
  reps: number;
}

interface ServerStudyCounts {
  total: number;
  due: number;
  new: number;
  reviewed_today: number;
}

const toStudyCard = (c: ServerStudyCard): StudyCard => ({
  id: c.id,
  documentId: c.document_id,
  sourceName: c.source_name,
  chunkIndex: c.chunk_index,
  page: c.page ?? null,
  passage: c.passage,
  question: c.question,
  answer: c.answer,
  topic: c.topic,
  origin: c.origin,
  dueOn: c.due_on,
  reps: c.reps,
});

const toStudyCounts = (c: ServerStudyCounts): StudyCounts => ({
  total: c.total,
  due: c.due,
  new: c.new,
  reviewedToday: c.reviewed_today,
});

// `today` is the device's calendar day (see services/localDay.ts)
// With a topic only its cards ("" = those without one); the counts are always those of every card
export async function getDueCards(today: string, limit = 20, topic?: string): Promise<{ cards: StudyCard[]; counts: StudyCounts }> {
  const body = await getJson<{ cards: ServerStudyCard[]; counts: ServerStudyCounts }>(
    "/api/study/cards/due?" + new URLSearchParams({ today, limit: String(limit), ...(topic === undefined ? {} : { topic }) }).toString(),
  );
  return { cards: body.cards.map(toStudyCard), counts: toStudyCounts(body.counts) };
}

export async function getStudyCounts(today: string): Promise<StudyCounts> {
  return toStudyCounts(await getJson<ServerStudyCounts>("/api/study/counts?" + new URLSearchParams({ today }).toString()));
}

// How far the user is with each topic, the weakest first
export async function getStudyTopics(today: string): Promise<StudyTopic[]> {
  return (await getJson<{ topics: StudyTopic[] }>("/api/study/topics?" + new URLSearchParams({ today }).toString())).topics;
}

export async function reviewCard(id: string, grade: StudyGrade, today: string): Promise<StudyCard> {
  const body = await sendJson<ServerStudyCard>("POST", "/api/study/cards/" + encodeURIComponent(id) + "/review", { grade, today });
  return toStudyCard(body as ServerStudyCard);
}

// One document's cards in reading order, or with no document the newest cards from everywhere
export async function getCards(documentId = ""): Promise<StudyCard[]> {
  const query = documentId ? "?" + new URLSearchParams({ document_id: documentId }).toString() : "";
  const body = await getJson<{ cards: ServerStudyCard[] }>("/api/study/cards" + query);
  return body.cards.map(toStudyCard);
}

export async function deleteCard(id: string): Promise<void> {
  await sendJson<null>("DELETE", "/api/study/cards/" + encodeURIComponent(id));
}

// Unlike the other calls, a 404, 409, 422, 429 or 503 here each carry a plain sentence the person should read
// ("too little text", "wait 60 seconds"), so it is passed on.
async function sendStudy<T>(method: string, path: string, body: unknown, failed: string): Promise<T> {
  const response = await fetch(API_BASE_URL + "/api/study" + path, {
    method,
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

  if (response.status === 401) throw new UnauthorizedError();

  if (!response.ok) {
    let detail = "";
    try {
      const found = (await response.json()) as { detail?: unknown };
      detail = typeof found.detail === "string" ? found.detail : "";
    } catch {
      // not JSON
    }
    // "wait 3120 seconds" says little: the hourly limit is told in minutes
    const wait = response.status === 429 ? /sets of flashcards.* (\d+) seconds/.exec(detail) : null;
    if (wait) {
      const minutes = Math.ceil(Number(wait[1]) / 60);
      detail =
        "You have reached the hourly limit for flashcards, quizzes and study guides. Try again in about " +
        (minutes === 1 ? "1 minute." : minutes + " minutes.");
    }
    throw new Error(detail || failed + " Please try again.");
  }

  return (await response.json()) as T;
}

// Makes flashcards from up to 5 documents
export async function generateCards(documentIds: string[], count: number, today: string): Promise<GenerateResult> {
  const body = await sendStudy<{ saved: number; skipped: number; document_names: string[] }>(
    "POST", "/generate", { document_ids: documentIds, count, today }, "Flashcards could not be made.",
  );
  return { saved: body.saved, skipped: body.skipped, documentNames: body.document_names };
}

// Rates a flashcard or an answer; rating "" takes it back
export async function rateStudy(input: { kind: RatedKind; id: string; rating: Rating; reason: RatingReason | "" }): Promise<void> {
  await sendJson<null>("POST", "/api/study/feedback", input);
}

// A quiz from up to 5 documents. Nothing is saved.
export async function makeQuiz(documentIds: string[], count: number, kind: QuizKind): Promise<QuizQuestion[]> {
  const body = await sendStudy<{ questions: (Omit<QuizQuestion, "documentName"> & { document_name: string })[] }>(
    "POST", "/quiz", { document_ids: documentIds, count, kind }, "The quiz could not be made.",
  );
  return body.questions.map(({ document_name, ...question }) => ({ ...question, documentName: document_name }));
}

// Which key points (their places) stand in a short answer. Nothing is saved.
export async function markAnswer(question: string, points: string[], answer: string): Promise<number[]> {
  const body = await sendStudy<{ there: number[] }>(
    "POST", "/quiz/mark", { question, points, answer }, "Your answer could not be marked.",
  );
  return body.there;
}

// A study guide from up to 5 documents. Nothing is saved.
export async function makeGuide(documentIds: string[]): Promise<StudyGuide> {
  const body = await sendStudy<{ guide: string; sources: RetrievedMessage[]; document_names: string[]; partial: boolean }>(
    "POST", "/guide", { document_ids: documentIds }, "The study guide could not be made.",
  );
  return { guide: body.guide, sources: body.sources, documentNames: body.document_names, partial: body.partial };
}

// Asks a question about the chosen documents. `extra` also asks for a part from the web or from the AI's own
// knowledge; `onlyExtra` leaves the notes answer out. `earlier` is the talk before it, oldest first.
export async function askNotes(input: {
  question: string;
  documentIds: string[];
  extra?: StudyExtra;
  onlyExtra?: boolean;
  earlier?: { question: string; answer: string }[];
}): Promise<StudyAnswer> {
  const body = await sendStudy<{
    covered: boolean; answer: string; sources: RetrievedMessage[];
    extra: string; extra_kind: StudyExtra; extra_sources: RetrievedMessage[];
  }>(
    "POST", "/ask",
    {
      question: input.question, document_ids: input.documentIds, extra: input.extra ?? "",
      only_extra: input.onlyExtra ?? false, earlier: input.earlier ?? [],
    },
    "Your question could not be answered.",
  );

  return {
    covered: body.covered, answer: body.answer, sources: body.sources,
    extra: body.extra, extraKind: body.extra_kind, extraSources: body.extra_sources,
  };
}

// Saves a card the user wrote or kept from an answer. False when the same card was already saved.
export async function createCard(
  input: StudyCardText & { origin: "own" | "web" | "ai" }, today: string,
): Promise<boolean> {
  const { question, answer, topic, origin } = input;
  const body = await sendStudy<{ saved: number }>(
    "POST", "/cards", { question, answer, topic, origin, today }, "The card could not be saved.",
  );
  return body.saved > 0;
}

export async function updateCard(id: string, input: StudyCardText): Promise<StudyCard> {
  const { question, answer, topic } = input;
  return toStudyCard(
    await sendStudy<ServerStudyCard>(
      "PUT", "/cards/" + encodeURIComponent(id), { question, answer, topic }, "The card could not be saved.",
    ),
  );
}
