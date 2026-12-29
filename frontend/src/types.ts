export type MessageRole = "user" | "assistant";
export type MessageStatus = "pending" | "sent" | "failed";
export type ConnectionStatus = "connecting" | "connected" | "reconnecting" | "offline";

export interface RetrievedPayload {
  message_id?: string;
  user_id?: string;
  conversation_id?: string;
  role?: string;
  content?: string;
  timestamp?: string;
  // Set only for an excerpt from an uploaded document
  document_id?: string;
  filename?: string;
  chunk_index?: number;
  section_title?: string;
  page?: number;
  chunk_type?: string; // text | table | ocr | image_caption
  // Set only for a web source (filename is then the site)
  url?: string;
  source_kind?: string;
  web_query?: string;
}

export interface RetrievedMessage {
  id?: string;
  score?: number;
  payload?: RetrievedPayload;
}

export interface ChatMessage {
  id: string;
  role: MessageRole;
  content: string;
  createdAt: string;
  status?: MessageStatus;
  context?: RetrievedMessage[];
  error?: string;
  forgotten?: boolean; // the AI no longer uses it; still shown here
  remembered?: string[]; // facts about the user saved after approval
  journaled?: number; // journal entries saved after approval
  recorded?: number; // number records saved after approval
  recordedList?: string; // the one list they went into
  reminder?: ReminderResult; // after the card of a reminder was approved
  attachments?: Attachment[]; // documents sent with a question
  proposal?: FactProposal; // answers only: facts waiting for the user's approval
  cards?: BudgetCardData[]; // answers only: the budgets this answer showed
}

// One item of a checklist that has a budget
export interface BudgetItem {
  id: string;
  name: string;
  amount: string; // "0" = no price yet
  unit: string;
  done: boolean;
}

// Where one list's budget stood at `as_of`. Amounts are text, worked out by the server.
export interface BudgetCardData {
  list_id: string;
  list_name: string;
  checklist: boolean;
  budget: string;
  unit: string;
  spent: string;
  planned: string;
  remaining: string; // negative when over
  over: boolean;
  skipped: number;
  missing: string[]; // units with no rate yet
  converted: string[]; // units counted through a rate
  items: BudgetItem[]; // checklist only
  as_of: string;
  sentence: string; // the fixed one-line text, notes about rates included
}

// The reply to ticking an item from its card
export interface BudgetTickResult {
  message_id: string; // the confirmation added to the chat; "" when nothing changed
  text: string;
  card: BudgetCardData | null;
}

// One fact the AI would like to remember (nothing is saved until approved)
export interface ProposedFact {
  index: number;
  op: "add" | "update" | "replace" | string;
  text: string;
  previous: string; // update/replace: the fact it would change
  kind?: "fact" | "journal" | "record" | "reminder" | string; // missing = fact
  title?: string; // journal only
  date?: string; // journal only: YYYY-MM-DD, worked out by the server
  date_unsure?: boolean; // journal only: the message gave no clear day
  amount?: string; // record only: a decimal number as text
  unit?: string; // record only ("" = no unit)
  category?: string; // record only
  date_assumed?: boolean; // record only: the message gave no day, so today is in `date`
  list_id?: string; // record only: the list it will be saved into
  list_name?: string; // record only: that list's name
  sets?: number; // record only, workouts: 0 = not given
  reps?: number;
  weight?: string; // a decimal number as text
  weight_unit?: string;
  minutes?: number;
  detail_text?: string; // record only: the details as one line, "3 x 10 at 40 kg, 25 min"
  time?: string; // reminder only: HH:MM (its day is in `date`)
  repeat?: string; // reminder only: "none", "daily", "weekly" or "monthly"
}

// What became of the reminder on an approved card
export interface ReminderResult {
  saved: number;
  problem: string; // why it was not set ("" = it was)
}

// The facts proposed from one question; thread_id resumes the paused turn
export interface FactProposal {
  thread_id: string;
  conversation_id: string;
  user_message_id: string;
  assistant_message_id: string;
  created_at: string;
  items: ProposedFact[];
}

// A document sent with a question, shown on the question
export interface Attachment {
  document_id: string;
  filename: string;
}

// A name the user groups documents, chats, lists and journal entries under
export interface Space {
  id: string;
  name: string;
}

export interface Conversation {
  id: string;
  title: string;
  createdAt: string;
  updatedAt: string;
  // The chat this one continues, and the chat that continues this one
  continuedFrom?: string | null;
  continuedTo?: string | null;
  // Created in this browser, but the server has not seen a message for it yet
  isLocal?: boolean;
  spaceId?: string | null; // its space; missing or null = none
}

// ---- Paginated REST responses (backend/orchestrator/history.py) ----
export interface Page<T> {
  items: T[];
  next_cursor: string | null; // null on the last page
}

export interface ServerConversation {
  id: string;
  title: string | null;
  created_at: string;
  updated_at: string;
  continued_from?: string | null;
  continued_to?: string | null;
  space_id?: string | null;
}

export interface ServerMessage {
  id: string;
  role: MessageRole;
  content: string;
  created_at: string;
  // The sources an answer was written with (document parts and older
  // messages). Saved with the answer, so they come back with the history.
  results?: RetrievedMessage[];
  forgotten?: boolean;
  attachments?: Attachment[];
  proposal?: FactProposal | null;
  cards?: BudgetCardData[];
}

export type WebMode = "auto" | "always";

export interface ChatRequest {
  query: string;
  conversation_id?: string;
  user_message_id?: string; // the idempotency key
  regenerate?: boolean; // true = a new answer to the same question
  document_ids?: string[]; // uploaded documents to search (max 5)
  web_mode?: WebMode; // left out = no web search
  space_id?: string; // the space a new chat is made in
  temporary?: boolean; // nothing of it is saved
  time_zone?: string; // the browser's zone name: dates journal entries offered from it
}

export interface ChatResponse {
  query?: string;
  answer: string;
  conversation_id?: string;
  results: RetrievedMessage[];
  user_message_id?: string;
  assistant_message_id?: string; // the server's id for the answer
}

export interface Identity {
  userId: string;
  displayName: string;
  email: string;
  // Both come from the server. They only decide what is shown: the server checks every request again.
  isAdmin?: boolean;
  mustChangePassword?: boolean; // an administrator reset the password: nothing else works until it is changed
  emailUnverified?: boolean; // the address is not confirmed yet: nothing that asks the AI works
}

// A browser that is signed in to the account. `id` stands for the session; it is not the session's own id
export interface SignedInDevice {
  id: string;
  device: string;
  signedIn: string;
  lastUsed: string;
  current: boolean;
}

export type SecurityEventKind =
  | "new_device" | "password_changed" | "password_reset" | "password_reset_by_admin"
  | "device_signed_out" | "others_signed_out" | "email_confirmed" | "data_downloaded";

export interface SecurityEvent {
  id: string;
  kind: SecurityEventKind;
  device: string;
  at: string;
}

// One account on the administrator's Usage page: numbers only
export interface AdminUser {
  id: string;
  username: string;
  email: string;
  isAdmin: boolean;
  isBlocked: boolean;
  mustChangePassword: boolean;
  messagesToday: number;
  openSessions: number;
}

export interface Invite {
  id: string;
  email: string;
  expiresAt: string;
}

export interface AdminUsers {
  total: number;
  dailyLimit: number;
  users: AdminUser[];
}

// ---- Documents (backend/ingestion, through /api/documents) ----
export type DocumentStatus =
  | "pending"
  | "processing"
  | "ready"
  | "failed"
  | "deleting";

export interface DocumentInfo {
  id: string;
  filename: string;
  status: DocumentStatus;
  stage?: string;
  // A short safe code such as "no_text" (see components/documentStatus.ts)
  error?: string;
  chunkCount?: number;
  sizeBytes?: number;
  // The original can be opened; some pages were scans
  hasOriginal?: boolean;
  scanned?: boolean;
  // Scanned pages of a PDF that were not read (over the OCR limits, or failed)
  skippedPages?: number;
  spaceId?: string | null;
  createdAt: string;
}

export interface ServerDocument {
  id: string;
  filename: string;
  status: DocumentStatus;
  stage?: string | null;
  error?: string | null;
  chunk_count?: number | null;
  size_bytes?: number;
  has_original?: boolean;
  scanned?: boolean;
  chunking?: { ocr_skipped_pages?: number } | null;
  space_id?: string | null;
  created_at: string | null;
}

// A short, long-term fact about the user (the Facts tab)
export interface Fact {
  id: string;
  content: string;
  user_edited: boolean; // written or edited by the user: kept even if its messages are forgotten
  created_at: string;
  updated_at: string;
  conversation_id: string | null; // where it was first said
  message_id: string | null;
}

// One question from any chat, as listed in the memory panel
export interface Memory {
  conversation_id: string;
  conversation_title: string;
  message_id: string;
  question: string;
  answer: string; // empty = never answered
  created_at: string;
  forgotten: boolean;
}

export interface JournalEntry {
  id: string;
  title: string;
  content: string;
  entryDate: string; // YYYY-MM-DD, the user's calendar day
  mood?: number | null; // 1 to 5, how the user felt; none given = null
  tags?: string[]; // the user's own labels
  spaceId?: string | null;
}

export interface JournalSummary {
  id: string;
  title: string;
  entryDate: string;
  preview: string;
  content?: string; // short lists carry the full text
  mood?: number | null;
  tags?: string[];
  spaceId?: string | null;
}

// A day that has entries: how many, and the average of their moods
export interface JournalDay {
  date: string; // YYYY-MM-DD
  count: number;
  mood: number | null;
}

// A short summary of some entries, written from those entries only
export interface JournalSummaryResult {
  text: string; // empty when no entry matched
  used: { id: string; title: string; entryDate: string }[]; // J1, J2 ... in this order
  matched: number; // more than `used` when only the newest were read
}

export interface JournalList {
  items: JournalSummary[];
  total: number; // all of the user's entries
  matched: number; // how many fit the search and dates
}

// A number record on the Tracker page
export interface ExpenseRecord {
  id: string;
  amount: string; // a decimal number as text
  unit: string; // "" = no unit
  category: string;
  entryDate: string; // YYYY-MM-DD
  listId?: string; // the list it belongs to (none = the default list when saving)
  done?: boolean; // a checklist item that has been ticked off (bought)
  // Workout details, in a workout list; missing = not given
  sets?: number;
  reps?: number;
  weight?: string; // a decimal number as text
  weightUnit?: string;
  minutes?: number;
}

// A named list of records: "Groceries" (spending) or "Workouts" (workout)
export interface TrackerList {
  id: string;
  name: string;
  kind: "spending" | "workout" | "habit" | "total" | "average" | "reading";
  isDefault: boolean;
  count: number;
  checklist: boolean; // a spending list whose items are ticked off; its prices may wait
  spaceId?: string | null;
}

// The numbers one service serves about itself (common/metrics.py): counts and times only
export interface ServiceMetrics {
  service: string;
  uptime_seconds: number;
  bucket_bounds: number[]; // seconds
  providers: Record<string, {
    limit: number;
    in_flight: number;
    breaker: { state: "closed" | "open" | "half_open"; failures: number; retry_in_seconds: number };
    ops: Record<string, { calls: number; outcomes: Record<string, number>; total_seconds: number; max_seconds: number; buckets: number[] }>;
  }>;
  caches: Record<string, { hits: number; misses: number }>;
  tokens: { step: string; model: string; calls: number; prompt: number; completion: number }[];
}

// One line of the totals the server added up
export interface ExpenseTotal {
  category: string;
  unit: string;
  total: string;
  count: number;
}

// ---- Study mode ----

export type StudyGrade = "again" | "good" | "easy";

// Where a card came from: the user's documents, the user, or an answer from outside the notes
export type StudyOrigin = "notes" | "own" | "web" | "ai";

// A question with its answer, reviewed on a schedule
export interface StudyCard {
  id: string;
  documentId: string;
  sourceName: string;
  chunkIndex: number;
  page: number | null; // null when the document has no pages (text, markdown)
  passage: string; // the text the question came from, "" for a card that is not from the notes
  question: string;
  answer: string; // Markdown
  topic: string; // "" when it has none
  origin: StudyOrigin;
  dueOn: string; // YYYY-MM-DD
  reps: number;
}

export interface StudyCounts {
  total: number;
  due: number;
  new: number; // never reviewed
  reviewedToday: number;
}

export interface StudyTopic {
  topic: string; // "" = the cards without one
  cards: number;
  due: number;
  known: number; // cards that come back after 21 days or more
  lapses: number; // how often its cards were forgotten
}

export interface GenerateResult {
  saved: number;
  skipped: number;
  documentNames: string[]; // the documents that gave cards
}

export type QuizKind = "choice" | "blank" | "short";

export interface QuizQuestion {
  topic: string;
  question: string; // of a blank: the sentence with "_____" for the missing word
  options: string[]; // none unless it is multiple choice
  answer: string; // of a blank: the missing word, else ""
  points: string[]; // of a short answer: the key points, else none
  correct: number; // the place of the right option
  reason: string; // "" when the notes did not support the one that was given
  passage: string; // the text of the notes that proves the answer
  documentName: string;
  page: number | null;
}

export interface StudyGuide {
  guide: string; // Markdown whose [C1] labels count `sources`
  sources: RetrievedMessage[];
  documentNames: string[];
  partial: boolean; // some of the notes were not read
}

// What may be added to an answer from the notes, when the user asks for it
export type StudyExtra = "" | "web" | "ai";

export interface StudyAnswer {
  covered: boolean; // the notes answer the question
  answer: string; // Markdown whose [C1] labels count `sources`; "" when not covered
  sources: RetrievedMessage[];
  extra: string; // Markdown from outside the notes, its labels count `extraSources`; "" when there is none
  extraKind: StudyExtra;
  extraSources: RetrievedMessage[];
}

export interface StudyCardText {
  question: string;
  answer: string;
  topic: string;
}
